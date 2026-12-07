import json
import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch, MagicMock

from backend.refyn.runners import (
    TrustedLocalRunner,
    DockerConfig,
    DockerRunner,
    VerificationPending,
)
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.verification import bundle_digest
from backend.refyn.gemini import WorkflowError


class LocalPolicyTests(unittest.TestCase):
    def test_disabled_docker_and_unreviewed_never_spawn(self):
        files = {"module.py": b"pass"}
        with (
            patch.dict(os.environ, {"REFYN_TRUSTED_LOCAL_ENABLED": "0"}),
            patch("backend.refyn.runners.subprocess.Popen") as spawn,
        ):
            runner = TrustedLocalRunner(
                uuid4(),
                "owner",
                "https://github.com/example/fixture.git",
                snapshot_digest(files),
            )
            with self.assertRaisesRegex(VerificationPending, "disabled"):
                runner.execute("3.10", files, {})
            docker = DockerRunner(
                DockerConfig(
                    endpoint="https://runner.invalid",
                    baseline_image="fixture@sha256:" + "a" * 64,
                    target_image="fixture@sha256:" + "b" * 64,
                )
            )
            with self.assertRaisesRegex(VerificationPending, "deferred"):
                docker.execute("3.10", files, {})
            spawn.assert_not_called()

    def test_local_docker_rejects_inputs_without_exact_review(self):
        docker = DockerRunner(
            DockerConfig(
                endpoint="local",
                baseline_image="sha256:" + "a" * 64,
                target_image="sha256:" + "b" * 64,
            ),
            (uuid4(), "owner", "urn:refyn:fixture", "a" * 64),
        )
        with (
            patch.dict(os.environ, {"REFYN_REVIEWED_FIXTURES": ""}),
            patch("backend.refyn.runners.subprocess.Popen") as spawn,
        ):
            with self.assertRaisesRegex(VerificationPending, "fixture_review_required"):
                docker.execute("3.12", {"subject.py": b"pass"}, {})
            spawn.assert_not_called()

    def test_registry_binds_owner_project_original_candidate_runtime_and_tests(self):
        files = {"module.py": b"pass"}
        tests = {"test_one.py": b"def test_one(): assert True"}
        project = uuid4()
        digest = snapshot_digest(files)
        url = "https://github.com/example/fixture.git"
        record = dict(
            project_id=str(project),
            owner="alice",
            repository_url=url,
            original_hash=digest,
            revision_hash=digest,
            bundle_hash=bundle_digest(files, tests),
            runtime="3.10",
            reviewed_by="policy-test",
            project_owned=True,
            manually_reviewed=True,
        )
        with tempfile.TemporaryDirectory() as folder:
            registry = Path(folder) / "review.json"
            registry.write_text(json.dumps([record]))
            with (
                patch.dict(
                    os.environ,
                    {
                        "REFYN_TRUSTED_LOCAL_ENABLED": "1",
                        "REFYN_REVIEWED_FIXTURES": str(registry),
                    },
                ),
                patch("backend.refyn.runners.subprocess.Popen") as spawn,
            ):
                for identity, rt, src, bundle in [
                    ((project, "bob", url, digest), "3.10", files, tests),
                    ((uuid4(), "alice", url, digest), "3.10", files, tests),
                    ((project, "alice", url, "a" * 64), "3.10", files, tests),
                    (
                        (project, "alice", "https://github.com/other/r.git", digest),
                        "3.10",
                        files,
                        tests,
                    ),
                    ((project, "alice", url, digest), "3.12", files, tests),
                    (
                        (project, "alice", url, digest),
                        "3.10",
                        {"module.py": b"changed"},
                        tests,
                    ),
                    (
                        (project, "alice", url, digest),
                        "3.10",
                        files,
                        {"test_one.py": b"changed"},
                    ),
                ]:
                    with (
                        self.subTest(identity=identity, rt=rt),
                        self.assertRaisesRegex(
                            VerificationPending, "exact_fixture_review"
                        ),
                    ):
                        TrustedLocalRunner(*identity).execute(rt, src, bundle)
                spawn.assert_not_called()

    def test_timeout_terminates_simulated_process_tree(self):
        import sys

        project = uuid4()
        files = {"fixture.py": b"pass"}
        bundle = {"test_fixture.py": b"def test_fixture(): assert True"}
        digest = snapshot_digest(files)
        url = "https://github.com/example/fixture.git"
        record = dict(
            project_id=str(project),
            owner="alice",
            repository_url=url,
            original_hash=digest,
            revision_hash=digest,
            bundle_hash=bundle_digest(files, bundle),
            runtime="3.10",
            reviewed_by="unit-policy-only",
            project_owned=True,
            manually_reviewed=True,
        )
        with tempfile.TemporaryDirectory() as folder:
            registry = Path(folder) / "review.json"
            registry.write_text(json.dumps([record]))
            proc = MagicMock()
            proc.poll.return_value = None
            child = MagicMock()
            with (
                patch.dict(
                    os.environ,
                    {
                        "REFYN_TRUSTED_LOCAL_ENABLED": "1",
                        "REFYN_REVIEWED_FIXTURES": str(registry),
                        "REFYN_FIXTURE_PYTHON_310": sys.executable,
                        "REFYN_FIXTURE_TIMEOUT": "1",
                    },
                ),
                patch("backend.refyn.runners.subprocess.Popen") as spawn,
                patch("backend.refyn.runners.psutil.Process") as process,
                patch("backend.refyn.runners.time.monotonic", side_effect=[0, 2]),
            ):
                spawn.return_value.__enter__.return_value = proc
                process.return_value.children.return_value = [child]
                with self.assertRaisesRegex(WorkflowError, "fixture_timeout"):
                    TrustedLocalRunner(project, "alice", url, digest).execute(
                        "3.10", files, bundle
                    )
                child.kill.assert_called_once()
                proc.kill.assert_called_once()
