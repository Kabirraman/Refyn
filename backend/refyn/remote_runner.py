"""Authenticated loopback-tunnel transport for the existing reviewed Docker runner."""

import asyncio
import base64
from contextlib import suppress
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import time
from threading import Event
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
import httpx
from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from .agent_contracts import Execution
from .gemini import WorkflowError
from .ingestion import relative_path, snapshot_digest
from .runners import DockerConfig, DockerRunner, VerificationPending
from .verification import bundle_digest

PAYLOAD_LIMIT = 20_000_000
RECEIPT_LIMIT = 2_000_000
MAX_SOURCE_BYTES = 12 * 1024 * 1024
PENDING_CODES = {
    "fixture_review_required",
    "exact_fixture_review_required",
    "docker_cli_unavailable",
    "remote_runner_busy",
    "fixture_timeout",
    "fixture_probe_failed",
}
RUNNER_FAILURES = {
    "fixture_runtime_mismatch",
    "job_cancelled",
    "review_registry_inside_artifacts",
}


def runner_key():
    key = os.getenv("REFYN_REMOTE_RUNNER_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise VerificationPending("remote_runner_key_missing_or_invalid")
    return bytes.fromhex(key)


def signature(key, purpose, path, nonce, body):
    digest = hashlib.sha256(body).hexdigest()
    message = f"refyn-runner-v1\n{purpose}\n{path}\n{nonce}\n{digest}".encode()
    return hmac.digest(key, message, "sha256").hex()


def serialize(payload):
    return json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode()


def loopback_endpoint(value):
    try:
        url = urlsplit(value)
        if (
            url.scheme == "http"
            and url.hostname == "127.0.0.1"
            and url.port
            and url.netloc == f"127.0.0.1:{url.port}"
            and url.path in {"", "/"}
            and not url.query
            and not url.fragment
        ):
            return f"http://127.0.0.1:{url.port}"
    except ValueError:
        pass
    raise VerificationPending("remote_runner_requires_loopback_tunnel")


def unpack(files, max_files, max_bytes):
    if not isinstance(files, dict) or len(files) > max_files:
        raise ValueError("Invalid file count")
    decoded = {}
    used = 0
    for path, data in files.items():
        relative_path(path)
        if not isinstance(data, str) or len(data) > PAYLOAD_LIMIT:
            raise ValueError("Invalid file encoding")
        content = base64.b64decode(data, validate=True)
        used += len(content)
        if used > max_bytes:
            raise ValueError("Input too large")
        decoded[path] = content
    return decoded


class RemoteDockerRunner:
    backend = "docker"

    def __init__(self, endpoint, identity, cancelled=lambda: False):
        self.endpoint = endpoint
        self.identity = identity
        self.cancelled = cancelled

    def exchange(self, client, path, body, key, endpoint):
        nonce = f"{int(time.time())}-{uuid4().hex}"
        headers = {
            "X-Refyn-Nonce": nonce,
            "X-Refyn-Signature": signature(key, "request", path, nonce, body),
        }
        try:
            with client.stream(
                "POST", endpoint + path, content=body, headers=headers
            ) as response:
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > RECEIPT_LIMIT:
                        raise WorkflowError("remote_runner_receipt_too_large")
                expected = signature(key, "response", path, nonce, chunks)
                if not hmac.compare_digest(
                    response.headers.get("X-Refyn-Signature", ""), expected
                ):
                    raise VerificationPending("remote_runner_authentication_failed")
                return json.loads(chunks)
        except httpx.TransportError as exc:
            raise VerificationPending("remote_runner_unreachable") from exc
        except ValueError as exc:
            raise WorkflowError("remote_runner_invalid_receipt") from exc

    def execute(self, runtime, sources, generated_tests):
        if self.cancelled():
            raise WorkflowError("job_cancelled")
        if (
            len(sources) > 3000
            or len(generated_tests) > 200
            or sum(map(len, sources.values())) > MAX_SOURCE_BYTES
            or sum(map(len, generated_tests.values())) > 512_000
        ):
            raise VerificationPending("remote_runner_payload_too_large")
        endpoint, key = loopback_endpoint(self.endpoint), runner_key()
        project, owner, repository_url, original_hash = self.identity
        body = serialize(
            {
                "project_id": str(project),
                "owner": owner,
                "repository_url": repository_url,
                "original_hash": original_hash,
                "runtime": runtime,
                "sources": {
                    path: base64.b64encode(value).decode("ascii")
                    for path, value in sources.items()
                },
                "tests": {
                    path: base64.b64encode(value).decode("ascii")
                    for path, value in generated_tests.items()
                },
            }
        )
        if len(body) > PAYLOAD_LIMIT:
            raise VerificationPending("remote_runner_payload_too_large")
        with httpx.Client(
            timeout=httpx.Timeout(145, connect=5),
            trust_env=False,
            follow_redirects=False,
        ) as client:
            if self.exchange(client, "/v1/health", b"{}", key, endpoint) != {
                "ready": True
            }:
                raise VerificationPending("remote_runner_unavailable")
            if self.cancelled():
                raise WorkflowError("job_cancelled")
            result = self.exchange(client, "/v1/execute", body, key, endpoint)
        if self.cancelled():
            raise WorkflowError("job_cancelled")
        if not isinstance(result, dict):
            raise WorkflowError("remote_runner_invalid_receipt")
        code = result.get("error")
        if isinstance(code, str) and code in PENDING_CODES:
            raise VerificationPending(code)
        if isinstance(code, str) and code in RUNNER_FAILURES:
            raise WorkflowError(code)
        try:
            receipt = Execution.model_validate(result.get("receipt"))
        except ValidationError as exc:
            raise WorkflowError("remote_runner_invalid_receipt") from exc
        if (
            receipt.backend != "docker"
            or receipt.runtime != runtime
            or receipt.revision_hash != snapshot_digest(sources)
            or receipt.bundle_hash != bundle_digest(sources, generated_tests)
        ):
            raise WorkflowError("remote_runner_receipt_identity_mismatch")
        return receipt


def create_runner_app():
    key = runner_key()
    config = DockerConfig.model_validate_json(os.environ["REFYN_DOCKER_CONFIG"])
    if config.endpoint != "local":
        raise ValueError("The remote service requires local pinned Docker images")
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    nonces = {}
    execution_slot = asyncio.Lock()

    async def authenticated(request):
        nonce = request.headers.get("X-Refyn-Nonce", "")
        mac = request.headers.get("X-Refyn-Signature", "")
        if not re.fullmatch(r"[0-9]{10}-[0-9a-f]{32}", nonce) or not re.fullmatch(
            r"[a-f0-9]{64}", mac
        ):
            return None
        stamp = int(nonce.split("-", 1)[0])
        now = int(datetime.now(timezone.utc).timestamp())
        if abs(stamp - now) > 60:
            return None
        body = bytearray()
        try:
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    body.extend(chunk)
                    if len(body) > PAYLOAD_LIMIT:
                        return None
        except (TimeoutError, ClientDisconnect):
            return None
        if not hmac.compare_digest(
            mac, signature(key, "request", request.url.path, nonce, body)
        ):
            return None
        for seen, until in list(nonces.items()):
            if until < now:
                del nonces[seen]
        if nonce in nonces or len(nonces) >= 512:
            return None
        nonces[nonce] = stamp + 60
        return nonce, body

    def signed(path, nonce, content):
        body = serialize(content)
        return Response(
            body,
            media_type="application/json",
            headers={
                "X-Refyn-Signature": signature(key, "response", path, nonce, body),
                "Cache-Control": "no-store",
            },
        )

    @app.post("/v1/health")
    async def health(request: Request):
        auth = await authenticated(request)
        return (
            signed(request.url.path, auth[0], {"ready": True})
            if auth
            else Response(status_code=401)
        )

    @app.post("/v1/execute")
    async def execute(request: Request):
        auth = await authenticated(request)
        if not auth:
            return Response(status_code=401)
        nonce, body = auth
        if execution_slot.locked():
            return signed(request.url.path, nonce, {"error": "remote_runner_busy"})
        async with execution_slot:
            stop = Event()

            async def watch_disconnect():
                while not stop.is_set():
                    if await request.is_disconnected():
                        stop.set()
                        return
                    await asyncio.sleep(0.2)

            client = asyncio.create_task(watch_disconnect())
            try:
                inputs = json.loads(body)
                identity = (
                    UUID(inputs["project_id"]),
                    inputs["owner"],
                    inputs["repository_url"],
                    inputs["original_hash"],
                )
                sources = unpack(inputs["sources"], 3000, MAX_SOURCE_BYTES)
                tests = unpack(inputs["tests"], 200, 512_000)
                runner = DockerRunner(config, identity, stop.is_set)
                receipt = await asyncio.to_thread(
                    runner.execute, inputs["runtime"], sources, tests
                )
                result = {"receipt": receipt.model_dump()}
            except (KeyError, TypeError, ValueError, AttributeError):
                result = {"error": "fixture_probe_failed"}
            except WorkflowError as exc:
                code = str(exc)
                result = {
                    "error": code
                    if code in PENDING_CODES | RUNNER_FAILURES
                    else "fixture_probe_failed"
                }
            finally:
                stop.set()
                client.cancel()
                with suppress(asyncio.CancelledError):
                    await client
            return signed(request.url.path, nonce, result)

    return app
