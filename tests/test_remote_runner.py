"""Remote transport contract tests. No fixture code or Docker is executed."""

import os
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.refyn.gemini import WorkflowError
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.remote_runner import RemoteDockerRunner, create_runner_app, signature
from backend.refyn.runners import DockerConfig, VerificationPending
from tests.test_agents import TestRunner as ReceiptDouble


class RemoteRunnerTests(unittest.TestCase):
    def setUp(self):
        self.key = bytes.fromhex("ac" * 32)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "REFYN_REMOTE_RUNNER_KEY": self.key.hex(),
                    "REFYN_REVIEWED_FIXTURES": "",
                    "REFYN_DOCKER_CONFIG": DockerConfig(
                        endpoint="local",
                        baseline_image="sha256:" + "a" * 64,
                        target_image="sha256:" + "b" * 64,
                    ).model_dump_json(),
                },
            )
        )
        self.app = self.enterContext(TestClient(create_runner_app()))
        self.sources = {"subject.py": b"value = 1\n"}
        self.tests = {"test_subject.py": b"def test_value(): pass\n"}
        self.runner = RemoteDockerRunner(
            "http://127.0.0.1:8787",
            (
                uuid4(),
                "alice",
                "urn:refyn:test",
                snapshot_digest(self.sources),
            ),
        )

    def bridge(self, request):
        result = self.app.post(
            request.url.path, content=request.content, headers=dict(request.headers)
        )
        return httpx.Response(
            result.status_code, content=result.content, headers=result.headers
        )

    def execute(self):
        client = httpx.Client(transport=httpx.MockTransport(self.bridge))
        with patch("backend.refyn.remote_runner.httpx.Client", return_value=client):
            return self.runner.execute("3.10", self.sources, self.tests)

    def test_protocol_returns_authenticated_receipt_and_checks_content(self):
        simulated = ReceiptDouble().execute("3.10", self.sources, self.tests)
        with patch(
            "backend.refyn.remote_runner.DockerRunner.execute", return_value=simulated
        ):
            self.assertEqual(self.execute(), simulated)
        incorrect = simulated.model_copy(update={"revision_hash": "c" * 64})
        with patch(
            "backend.refyn.remote_runner.DockerRunner.execute", return_value=incorrect
        ):
            with self.assertRaisesRegex(WorkflowError, "receipt_identity_mismatch"):
                self.execute()

    def test_authenticated_payload_still_requires_operator_review(self):
        with patch("backend.refyn.runners.subprocess.Popen") as spawn:
            with self.assertRaisesRegex(VerificationPending, "fixture_review_required"):
                self.execute()
        spawn.assert_not_called()

    def test_rejects_unsigned_modified_and_replayed_requests(self):
        path = "/v1/health"
        self.assertEqual(self.app.post(path, content=b"{}").status_code, 401)
        nonce = f"{int(time.time())}-{uuid4().hex}"
        headers = {
            "X-Refyn-Nonce": nonce,
            "X-Refyn-Signature": signature(self.key, "request", path, nonce, b"{}"),
        }
        self.assertEqual(
            self.app.post(path, content=b"[]", headers=headers).status_code, 401
        )
        self.assertEqual(
            self.app.post(path, content=b"{}", headers=headers).status_code, 200
        )
        self.assertEqual(
            self.app.post(path, content=b"{}", headers=headers).status_code, 401
        )

    def test_untrusted_endpoint_and_tampered_receipt_are_rejected(self):
        self.runner.endpoint = "https://refyn.example.com"
        with self.assertRaisesRegex(VerificationPending, "requires_loopback"):
            self.execute()
        self.runner.endpoint = "http://127.0.0.1:8787"
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"ready": True})
            )
        )
        with patch("backend.refyn.remote_runner.httpx.Client", return_value=client):
            with self.assertRaisesRegex(VerificationPending, "authentication_failed"):
                self.runner.execute("3.10", self.sources, self.tests)
