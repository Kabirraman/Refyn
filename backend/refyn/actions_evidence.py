"""Offline signed GitHub Actions receipts for an exact, operator-reviewed job."""

from base64 import b64decode, b64encode
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import io
import gzip
import json
import os
from pathlib import Path
import re
from typing import Literal
from uuid import UUID

from pydantic import Field

from .agent_contracts import Contract, Execution
from .gemini import SECRET, WorkflowError
from .ingestion import snapshot_digest
from .remote_runner import MAX_SOURCE_BYTES, unpack
from .runners import DockerRunner, VerificationPending
from .verification import bundle_digest, is_test_path


MAX_RECEIPT = 4_000_000
MAX_PACKAGE = 36_000_000
PRIVATE_PARTS = frozenset({".git", ".refyn-local", ".refyn-workspaces", ".ssh"})
PRIVATE_NAMES = frozenset(
    {".env", ".refyn-local-token", ".netrc", "_netrc", "id_rsa", "id_ed25519"}
)
PRIVATE_SUFFIXES = frozenset(
    {".key", ".pem", ".pfx", ".p12", ".db", ".sqlite", ".sqlite3"}
)


def private_package_path(path):
    parts = path.casefold().split("/")
    name = parts[-1]
    return (
        bool(PRIVATE_PARTS.intersection(parts))
        or name in PRIVATE_NAMES
        or (name.startswith(".env.") and name not in {".env.example", ".env.sample"})
        or Path(name).suffix in PRIVATE_SUFFIXES
    )


class Subject(Contract):
    job_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    project_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    owner: str = Field(min_length=1, max_length=255)
    repository_url: str = Field(max_length=256)
    original_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    revision_id: str = Field(pattern=r"^[1-3]-[0-9a-f]{64}$")
    bundle_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @property
    def candidate_hash(self):
        return self.revision_id[2:]

    @property
    def identity(self):
        return (
            UUID(self.project_id),
            self.owner,
            self.repository_url,
            self.original_hash,
        )


class Evidence(Contract):
    schema_version: Literal[1] = 1
    subject: Subject
    actions_repository: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)
    commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    run_id: str = Field(pattern=r"^[0-9]{1,20}$")
    run_attempt: str = Field(pattern=r"^[0-9]{1,10}$")
    finished_at: str = Field(max_length=40)
    baseline_image: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    candidate_image: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    baseline: Execution
    candidate: Execution | None
    candidate_error: Literal["actions_candidate_runner_failed"] | None = None


def key():
    value = os.getenv("REFYN_ACTIONS_EVIDENCE_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise VerificationPending("actions_evidence_key_missing_or_invalid")
    return bytes.fromhex(value)


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def signed(evidence, secret):
    body = evidence.model_dump()
    mac = hmac.digest(
        secret, b"refyn-actions-evidence-v1\n" + canonical(body), "sha256"
    )
    return canonical({"evidence": body, "signature": mac.hex()})


def authenticated(data, secret):
    try:
        envelope = json.loads(data)
        body = envelope["evidence"]
        mac = envelope["signature"]
        expected = hmac.digest(
            secret, b"refyn-actions-evidence-v1\n" + canonical(body), "sha256"
        ).hex()
        if (
            not isinstance(mac, str)
            or not re.fullmatch(r"[0-9a-f]{64}", mac)
            or not hmac.compare_digest(mac, expected)
        ):
            raise VerificationPending("actions_evidence_signature_invalid")
        return Evidence.model_validate(body)
    except (ValueError, TypeError, KeyError) as exc:
        raise VerificationPending("actions_evidence_invalid") from exc


def encode_package(subject, original, candidate, tests):
    def pack(tree):
        return {p: b64encode(b).decode("ascii") for p, b in tree.items()}

    obj = dict(
        subject=subject.model_dump(),
        original=pack(original),
        candidate=pack(candidate),
        tests=pack(tests),
    )
    return b64encode(gzip.compress(canonical(obj), mtime=0))


def decode_package(encoded):
    if len(encoded) > 48_000:
        raise ValueError("Actions secret input exceeds the supported size")
    with gzip.GzipFile(fileobj=io.BytesIO(b64decode(encoded, validate=True))) as stream:
        data = stream.read(MAX_PACKAGE + 1)
    if len(data) > MAX_PACKAGE:
        raise ValueError("Expanded package exceeds the supported size")
    payload = json.loads(data)
    subject = Subject.model_validate(payload["subject"])
    original, candidate = (
        unpack(payload[name], 3000, MAX_SOURCE_BYTES)
        for name in ("original", "candidate")
    )
    tests = unpack(payload["tests"], 200, 512_000)
    if any(
        private_package_path(path) or SECRET.search(b.decode("utf8", errors="ignore"))
        for tree in (original, candidate, tests)
        for path, b in tree.items()
    ):
        raise ValueError("Sensitive content is not eligible for Actions transfer")
    changed = {p for p in original if original[p] != candidate.get(p)}
    if (
        candidate.keys() != original.keys()
        or not changed
        or any(not p.endswith(".py") or is_test_path(p) for p in changed)
        or not tests
        or snapshot_digest(original) != subject.original_hash
        or snapshot_digest(candidate) != subject.candidate_hash
        or bundle_digest(original, tests) != subject.bundle_hash
        or bundle_digest(candidate, tests) != subject.bundle_hash
    ):
        raise ValueError("Actions package identity mismatch")
    return subject, original, candidate, tests


def run_package(encoded, config):
    from .agents import test_errors
    from .runners import review_inputs
    from .scanners import scan_python
    from .verification import compare_scans

    if config.endpoint != "local":
        raise ValueError("Actions requires local pinned Docker images")
    subject, original, candidate, tests = decode_package(encoded)
    if subject.job_id != os.environ.get("REFYN_ACTIONS_JOB_ID"):
        raise ValueError("Dispatch job does not match the Actions package")
    review_inputs(subject.identity, "3.10", original, tests)
    review_inputs(subject.identity, "3.12", candidate, tests)
    for path in (p for p in original if original[p] != candidate[p]):
        before, after = (
            scan_python(path, tree[path]).model_dump() for tree in (original, candidate)
        )
        diff = compare_scans(original[path], candidate[path], before, after)
        if any(not result["available"] for result in diff.values()) or any(
            f["severity"] == "high" for f in diff["bandit"]["introduced"]
        ):
            raise WorkflowError("actions_static_security_gate_failed")
    runner = DockerRunner(config, subject.identity)
    before = runner.execute("3.10", original, tests)
    after = None
    candidate_error = None
    if not test_errors(before, "3.10", subject.original_hash, subject.bundle_hash):
        try:
            after = runner.execute("3.12", candidate, tests)
        except (WorkflowError, ValueError, OSError, KeyError):
            candidate_error = "actions_candidate_runner_failed"
    return Evidence(
        subject=subject,
        actions_repository=os.environ["GITHUB_REPOSITORY"],
        commit=os.environ["GITHUB_SHA"],
        run_id=os.environ["GITHUB_RUN_ID"],
        run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        finished_at=datetime.now(timezone.utc).isoformat(),
        baseline_image=config.baseline_image,
        candidate_image=config.target_image,
        baseline=before,
        candidate=after,
        candidate_error=candidate_error,
    )


class ActionsEvidenceRunner:
    backend = "docker"

    def __init__(self, job_id, identity, revision_id, cancelled):
        self.job_id, self.identity, self.revision_id = job_id, identity, revision_id
        self.cancelled = cancelled
        self.evidence = None
        self.provenance = None

    def load(self):
        repository = os.getenv("REFYN_ACTIONS_REPOSITORY", "")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
            raise VerificationPending("actions_repository_not_configured")
        root = Path(
            os.getenv("REFYN_ACTIONS_EVIDENCE_DIR", ".refyn-local/actions-evidence")
        ).resolve()
        path = root / (str(self.job_id) + ".json")
        try:
            if path.resolve() != path or not path.is_file():
                raise VerificationPending("actions_evidence_pending")
            with path.open("rb") as file:
                data = file.read(MAX_RECEIPT + 1)
        except OSError as exc:
            raise VerificationPending("actions_evidence_unreadable") from exc
        if len(data) > MAX_RECEIPT:
            raise VerificationPending("actions_evidence_invalid")
        result = authenticated(data, key())
        if (
            result.actions_repository.lower() != repository.lower()
            or result.subject.job_id != str(self.job_id)
            or result.subject.identity != self.identity
            or result.subject.revision_id != self.revision_id
        ):
            raise VerificationPending("actions_evidence_identity_mismatch")
        self.provenance = {
            "source": "github_actions",
            "repository": result.actions_repository,
            "commit": result.commit,
            "run_id": result.run_id,
            "run_attempt": result.run_attempt,
            "finished_at": result.finished_at,
            "baseline_image": result.baseline_image,
            "candidate_image": result.candidate_image,
            "evidence_sha256": sha256(data).hexdigest(),
        }
        return result

    def execute(self, runtime, sources, generated_tests):
        if self.cancelled():
            raise WorkflowError("job_cancelled")
        if self.evidence is None:
            self.evidence = self.load()
        receipt = {"3.10": self.evidence.baseline, "3.12": self.evidence.candidate}.get(
            runtime
        )
        if receipt is None:
            raise VerificationPending(
                self.evidence.candidate_error or "actions_runtime_receipt_missing"
            )
        if (
            receipt.backend != self.backend
            or receipt.runtime != runtime
            or receipt.revision_hash != snapshot_digest(sources)
            or receipt.bundle_hash != bundle_digest(sources, generated_tests)
            or receipt.bundle_hash != self.evidence.subject.bundle_hash
        ):
            raise VerificationPending("actions_runtime_receipt_mismatch")
        return receipt
