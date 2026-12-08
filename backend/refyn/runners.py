"""Execution policy lives outside the imported repository and cannot be granted by an API caller."""

import json
import os
import subprocess  # nosec B404  # Reviewed fixtures run under explicit execution policies.
import tempfile
import time
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import psutil
from pydantic import BaseModel, ConfigDict, Field

from .agent_contracts import Execution
from .gemini import WorkflowError
from .ingestion import snapshot_digest
from .verification import bundle_digest


class VerificationPending(WorkflowError):
    pass


class ReviewedFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    owner: str = Field(min_length=1)
    repository_url: str
    original_hash: str = Field(pattern="^[0-9a-f]{64}$")
    revision_hash: str = Field(pattern="^[0-9a-f]{64}$")
    bundle_hash: str = Field(pattern="^[0-9a-f]{64}$")
    runtime: Literal["3.10", "3.12"]
    reviewed_by: str = Field(min_length=1)
    project_owned: Literal[True]
    manually_reviewed: Literal[True]


class DockerConfig(BaseModel):
    endpoint: str
    baseline_image: str = Field(pattern=r"^(?:[a-zA-Z0-9./:_-]+@)?sha256:[0-9a-f]{64}$")
    target_image: str = Field(pattern=r"^(?:[a-zA-Z0-9./:_-]+@)?sha256:[0-9a-f]{64}$")
    timeout_seconds: int = Field(default=120, gt=0, le=120)


def review_inputs(identity, runtime, sources, generated_tests):
    revision = snapshot_digest(sources)
    bundle = bundle_digest(sources, generated_tests)
    registry = Path(os.environ.get("REFYN_REVIEWED_FIXTURES", ""))
    if not registry.is_absolute() or not registry.is_file():
        raise VerificationPending("fixture_review_required")
    workspace_root = Path(
        os.environ.get("WORKSPACE_ROOT", ".refyn-workspaces")
    ).resolve()
    if registry.resolve().is_relative_to(workspace_root):
        raise WorkflowError("review_registry_inside_artifacts")
    reviews = [
        ReviewedFixture.model_validate(item)
        for item in json.loads(registry.read_text(encoding="utf8"))
    ]
    if not any(
        (r.project_id, r.owner, r.repository_url, r.original_hash) == identity
        and (r.runtime, r.revision_hash, r.bundle_hash) == (runtime, revision, bundle)
        for r in reviews
    ):
        raise VerificationPending("exact_fixture_review_required")
    return revision, bundle


class DockerRunner:
    """Use a dedicated Linux Docker daemon for explicitly reviewed fixture inputs."""

    backend = "docker"

    def __init__(self, config: DockerConfig, identity=None, cancelled=lambda: False):
        self.config = config
        self.identity = identity
        self.cancelled = cancelled

    def execute(self, runtime, sources, generated_tests):
        from .agents import write_tree

        if self.config.endpoint != "local":
            raise VerificationPending("docker_execution_deferred")
        if self.cancelled():
            raise WorkflowError("job_cancelled")
        if runtime not in {"3.10", "3.12"}:
            raise WorkflowError("fixture_runtime_mismatch")
        revision, bundle = review_inputs(
            self.identity, runtime, sources, generated_tests
        )
        image = (
            self.config.baseline_image
            if runtime == "3.10"
            else self.config.target_image
        )
        name = "refyn-fixture-" + uuid4().hex
        # Use the local daemon only and never forward worker credentials to the container.
        binary = next(
            (
                path
                for path in ("/usr/bin/docker", "/usr/local/bin/docker", "/bin/docker")
                if Path(path).is_file() and os.access(path, os.X_OK)
            ),
            None,
        )
        if binary is None:
            raise VerificationPending("docker_cli_unavailable")
        docker = [binary, "--host", "unix:///var/run/docker.sock"]
        with tempfile.TemporaryDirectory(prefix="refyn-docker-") as directory:
            root = Path(directory) / "input"
            if any(c in str(root) for c in (",", '"')):
                raise WorkflowError("invalid_docker_mount_path")
            env = {
                "PATH": "/usr/bin:/bin:/usr/local/bin",
                "HOME": directory,
                "DOCKER_CONFIG": directory,
            }
            write_tree(root / "source", sources)
            write_tree(root / "generated", generated_tests)
            for path in (root, *root.rglob("*")):
                path.chmod(0o755 if path.is_dir() else 0o644)
            scratch = "/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777"  # nosec B108  # Container tmpfs mount target.
            command = docker + [
                "run",
                "--rm",
                "--pull=never",
                "--name",
                name,
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--cpus=1",
                "--memory=1g",
                "--memory-swap=1g",
                "--pids-limit=128",
                "--user=65534:65534",
                "--tmpfs",
                scratch,
                "--mount",
                f"type=bind,source={root},target=/input,readonly",
                image,
                runtime,
            ]
            deadline = time.monotonic() + self.config.timeout_seconds
            try:
                with subprocess.Popen(  # nosec B603  # Pinned local Docker, exact review and fixed sandbox flags.
                    command,
                    shell=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    env=env,
                ) as process:
                    while True:
                        if self.cancelled() or time.monotonic() >= deadline:
                            process.kill()
                            raise WorkflowError(
                                "job_cancelled"
                                if self.cancelled()
                                else "fixture_timeout"
                            )
                        try:
                            output, _ = process.communicate(timeout=0.2)
                            break
                        except subprocess.TimeoutExpired:
                            continue
                    if process.returncode or len(output) > 2_000_000:
                        raise WorkflowError("fixture_probe_failed")
            except FileNotFoundError as exc:
                raise VerificationPending("docker_cli_unavailable") from exc
            finally:
                try:
                    subprocess.run(  # nosec B603  # Cleanup targets only the generated container name.
                        docker + ["rm", "-f", name],
                        shell=False,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    pass
            receipt = json.loads(output)
            if receipt["runtime"] != runtime:
                raise WorkflowError("fixture_runtime_mismatch")
            return Execution.model_validate(
                dict(
                    receipt,
                    revision_hash=revision,
                    bundle_hash=bundle,
                    backend=self.backend,
                )
            )


class TrustedLocalRunner:
    backend = "trusted_local"

    def __init__(
        self, project_id, owner, repository_url, original_hash, cancelled=lambda: False
    ):
        self.identity = (project_id, owner, repository_url, original_hash)
        self.cancelled = cancelled

    def execute(self, runtime, sources, generated_tests):
        from .agents import write_tree

        if os.getenv("REFYN_TRUSTED_LOCAL_ENABLED") != "1":
            raise VerificationPending("local_runner_disabled")
        revision, bundle = review_inputs(
            self.identity, runtime, sources, generated_tests
        )
        executable = Path(
            os.getenv("REFYN_FIXTURE_PYTHON_" + runtime.replace(".", ""), "")
        )
        if (
            not executable.is_absolute()
            or not executable.is_file()
            or (os.name == "nt" and executable.suffix.lower() != ".exe")
        ):
            raise VerificationPending("fixture_interpreter_unavailable")
        timeout = int(os.getenv("REFYN_FIXTURE_TIMEOUT", "120"))
        if not 1 <= timeout <= 120:
            raise WorkflowError("invalid_fixture_timeout")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_tree(root / "source", sources)
            write_tree(root / "generated", generated_tests)
            (root / "pytest.ini").write_text("[pytest]\n", encoding="ascii")
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper() in {"SYSTEMROOT", "WINDIR", "COMSPEC", "LANG"}
            }
            env.update(
                TEMP=directory,
                TMP=directory,
                TMPDIR=directory,
                HOME=directory,
                USERPROFILE=directory,
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
            )
            # The child imports only the reviewed tree, using a fixed operator interpreter and probe.
            if self.cancelled():
                raise WorkflowError("job_cancelled")
            command = [
                str(executable),
                "-I",
                str(Path(__file__).with_name("_fixture_probe.py").resolve()),
                runtime,
            ]
            started = time.monotonic()
            with subprocess.Popen(  # nosec B603  # Operator interpreter runs only exact reviewed fixtures.
                command,
                shell=False,
                cwd=root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as proc:
                try:
                    while proc.poll() is None:
                        if self.cancelled():
                            raise WorkflowError("job_cancelled")
                        if time.monotonic() - started >= timeout:
                            raise WorkflowError("fixture_timeout")
                        time.sleep(0.05)
                finally:
                    if proc.poll() is None:
                        for child in reversed(
                            psutil.Process(proc.pid).children(recursive=True)
                        ):
                            try:
                                child.kill()
                            except psutil.NoSuchProcess:
                                pass
                        proc.kill()
                if proc.returncode:
                    raise WorkflowError("fixture_probe_failed")
            receipt = json.loads((root / "receipt.json").read_text(encoding="utf8"))
            if receipt["runtime"] != runtime:
                raise WorkflowError("fixture_runtime_mismatch")
            return Execution.model_validate(
                dict(
                    receipt,
                    revision_hash=revision,
                    bundle_hash=bundle,
                    backend=self.backend,
                )
            )


def configured_runner(
    project_id, owner, url, original_hash, cancelled, *, job_id=None, revision_id=None
):
    mode = os.getenv("REFYN_EXECUTION_BACKEND", "pending")
    if mode == "pending":
        return None
    if mode == "trusted_local":
        return TrustedLocalRunner(project_id, owner, url, original_hash, cancelled)
    if mode == "docker_remote":
        from .remote_runner import RemoteDockerRunner

        return RemoteDockerRunner(
            os.getenv("REFYN_REMOTE_RUNNER_URL", ""),
            (project_id, owner, url, original_hash),
            cancelled,
        )
    if mode == "docker_actions":
        from .actions_evidence import ActionsEvidenceRunner

        if job_id is None or revision_id is None:
            return None
        return ActionsEvidenceRunner(
            job_id, (project_id, owner, url, original_hash), revision_id, cancelled
        )
    if mode == "docker":
        return DockerRunner(
            DockerConfig.model_validate_json(os.environ["REFYN_DOCKER_CONFIG"]),
            (project_id, owner, url, original_hash),
            cancelled,
        )
    raise WorkflowError("invalid_execution_backend")
