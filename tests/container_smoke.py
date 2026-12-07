"""Opt-in Actions smoke test for the Docker execution contract."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import tempfile
from threading import Thread
import time
from uuid import uuid4

import uvicorn

from backend.refyn.agents import test_errors
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.remote_runner import RemoteDockerRunner, create_runner_app
from backend.refyn.runners import DockerConfig
from backend.refyn.verification import bundle_digest


@contextmanager
def smoke_runner(config, identity):
    os.environ["REFYN_DOCKER_CONFIG"] = config.model_dump_json()
    os.environ["REFYN_REMOTE_RUNNER_KEY"] = secrets.token_hex(32)
    server = uvicorn.Server(uvicorn.Config(create_runner_app(), access_log=False))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Smoke runner failed to start")
                time.sleep(0.05)
            yield RemoteDockerRunner(f"http://127.0.0.1:{port}", identity)
        finally:
            server.should_exit = True
            thread.join(10)


def main():
    fixture = Path(__file__).resolve().parents[1] / "benchmarks/fixtures/list-type"
    original = {"subject.py": (fixture / "subject.py").read_bytes()}
    candidate = {
        "subject.py": original["subject.py"].replace(b"List[int]", b"list[int]")
    }
    if original == candidate:
        raise AssertionError("expected fixture annotation changed")
    tests = {path.name: path.read_bytes() for path in fixture.glob("test_*.py")}
    mutant = {
        "subject.py": candidate["subject.py"].replace(b"return x[::-1]", b"return []")
    }
    if mutant == candidate:
        raise AssertionError("expected a deliberate behavioral regression")
    baseline_hash = snapshot_digest(original)
    identity = (uuid4(), "ci", "urn:refyn:ci:list-type", baseline_hash)
    config = DockerConfig(
        endpoint="local",
        baseline_image=os.environ["BASELINE_IMAGE"],
        target_image=os.environ["TARGET_IMAGE"],
    )
    with tempfile.TemporaryDirectory() as folder:
        registry = Path(folder) / "reviewed.json"
        reviews = []
        for runtime, sources in (
            ("3.10", original),
            ("3.12", candidate),
            ("3.12", mutant),
        ):
            reviews.append(
                dict(
                    project_id=str(identity[0]),
                    owner=identity[1],
                    repository_url=identity[2],
                    original_hash=baseline_hash,
                    runtime=runtime,
                    revision_hash=snapshot_digest(sources),
                    bundle_hash=bundle_digest(sources, tests),
                    reviewed_by="committed-ci-fixture",
                    project_owned=True,
                    manually_reviewed=True,
                )
            )
        registry.write_text(json.dumps(reviews), encoding="utf8")
        os.environ["REFYN_REVIEWED_FIXTURES"] = str(registry)
        with smoke_runner(config, identity) as runner:
            receipts = verify_fixture(runner, original, candidate, mutant, tests)
        Path("container-receipts.json").write_text(
            json.dumps([receipt.model_dump() for receipt in receipts], indent=2),
            encoding="utf8",
        )


def verify_fixture(runner, original, candidate, mutant, tests):
    receipts = []
    for runtime, sources in (("3.10", original), ("3.12", candidate)):
        receipt = runner.execute(runtime, sources, tests)
        gates = test_errors(
            receipt,
            runtime,
            snapshot_digest(sources),
            bundle_digest(sources, tests),
        )
        if gates:
            raise AssertionError(gates)
        receipts.append(receipt)
    if receipts[0].test_ids != receipts[1].test_ids:
        raise AssertionError("test collection changed")
    rejected = runner.execute("3.12", mutant, tests)
    if "regression_failed" not in test_errors(
        rejected, "3.12", snapshot_digest(mutant), bundle_digest(mutant, tests)
    ):
        raise AssertionError("behavioral regression escaped the gate")
    receipts.append(rejected)
    return receipts


if __name__ == "__main__":
    main()
