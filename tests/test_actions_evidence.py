"""Signed evidence contract tests. Simulated receipts never leave disposable state."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.refyn.actions_evidence import (
    ActionsEvidenceRunner,
    Evidence,
    Subject,
    decode_package,
    encode_package,
    signed,
)
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.runners import VerificationPending
from backend.refyn.verification import bundle_digest
from tests.test_agents import TestRunner as RuntimeDouble


class ActionsEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.original = {"subject.py": b"value = 1\n"}
        self.candidate = {"subject.py": b"value: int = 1\n"}
        self.tests = {"test_value.py": b"def test_value(): pass\n"}
        self.subject = Subject(
            job_id=str(uuid4()),
            project_id=str(uuid4()),
            owner="alice",
            repository_url="https://github.com/fixture/review",
            original_hash=snapshot_digest(self.original),
            revision_id="1-" + snapshot_digest(self.candidate),
            bundle_hash=bundle_digest(self.original, self.tests),
        )
        self.receipt = Evidence(
            subject=self.subject,
            actions_repository="owner/refyn",
            commit="a" * 40,
            run_id="123",
            run_attempt="1",
            finished_at="2026-12-07T00:00:00Z",
            baseline_image="sha256:" + "b" * 64,
            candidate_image="sha256:" + "c" * 64,
            baseline=RuntimeDouble().execute("3.10", self.original, self.tests),
            candidate=RuntimeDouble().execute("3.12", self.candidate, self.tests),
        )
        self.file = self.root / (self.subject.job_id + ".json")
        self.key = bytes.fromhex("ae" * 32)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "REFYN_ACTIONS_REPOSITORY": "owner/refyn",
                    "REFYN_ACTIONS_EVIDENCE_DIR": str(self.root),
                    "REFYN_ACTIONS_EVIDENCE_KEY": self.key.hex(),
                },
            )
        )

    def runner(self, revision=None):
        return ActionsEvidenceRunner(
            self.subject.job_id,
            self.subject.identity,
            revision or self.subject.revision_id,
            lambda: False,
        )

    def test_package_hashes_and_protected_tests(self):
        package = encode_package(
            self.subject, self.original, self.candidate, self.tests
        )
        self.assertEqual(
            decode_package(package),
            (self.subject, self.original, self.candidate, self.tests),
        )
        mismatched = encode_package(
            self.subject, self.original, self.candidate, {"test_value.py": b"changed"}
        )
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            decode_package(mismatched)

    def test_package_rejects_private_files_even_when_hashes_match(self):
        for path in (
            "config/.ENV.local",
            "cache/events.sqlite3",
            ".refyn-local-token",
            "signing.pem",
        ):
            with self.subTest(path=path):
                original = {**self.original, path: b"fixture"}
                candidate = {**self.candidate, path: b"fixture"}
                subject = self.subject.model_copy(
                    update={
                        "original_hash": snapshot_digest(original),
                        "revision_id": "1-" + snapshot_digest(candidate),
                        "bundle_hash": bundle_digest(original, self.tests),
                    }
                )
                with self.assertRaisesRegex(ValueError, "Sensitive content"):
                    decode_package(
                        encode_package(subject, original, candidate, self.tests)
                    )

    def test_signature_and_provenance_are_required(self):
        with self.assertRaisesRegex(VerificationPending, "evidence_pending"):
            self.runner().execute("3.10", self.original, self.tests)
        unsigned = json.loads(signed(self.receipt, self.key))
        unsigned["evidence"]["candidate"]["passed"] += 1
        self.file.write_text(json.dumps(unsigned), encoding="utf8")
        with self.assertRaisesRegex(VerificationPending, "signature_invalid"):
            self.runner().execute("3.10", self.original, self.tests)
        self.file.write_bytes(signed(self.receipt, self.key))
        with self.assertRaisesRegex(VerificationPending, "identity_mismatch"):
            self.runner("2-" + snapshot_digest(self.candidate)).execute(
                "3.10", self.original, self.tests
            )
        with (
            patch.dict(os.environ, {"REFYN_ACTIONS_REPOSITORY": "other/refyn"}),
            self.assertRaisesRegex(VerificationPending, "identity_mismatch"),
        ):
            self.runner().execute("3.10", self.original, self.tests)

    def test_both_receipts_bind_to_actual_local_artifacts(self):
        self.file.write_bytes(signed(self.receipt, self.key))
        runner = self.runner()
        self.assertEqual(
            runner.execute("3.10", self.original, self.tests), self.receipt.baseline
        )
        self.assertEqual(
            runner.execute("3.12", self.candidate, self.tests), self.receipt.candidate
        )
        self.assertEqual(runner.provenance["source"], "github_actions")
        with self.assertRaisesRegex(VerificationPending, "receipt_mismatch"):
            runner.execute("3.12", self.original, self.tests)
        self.file.write_bytes(
            signed(self.receipt.model_copy(update={"candidate": None}), self.key)
        )
        with self.assertRaisesRegex(VerificationPending, "receipt_missing"):
            self.runner().execute("3.12", self.candidate, self.tests)
