"""Exercise the shipped API factory, migration, restart and SQLite metadata restore."""
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import create_engine

from backend.refyn.api import jobs, projects

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def serve(env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.refyn.api:create_app",
                                "--factory", "--host", "127.0.0.1", "--port", str(port)],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False) as client:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("API process exited before startup")
                try:
                    if client.get("health/live").status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.1)
            else:
                raise TimeoutError("API startup timed out")
            yield client
    finally:
        if os.name == "nt" and process.poll() is None:
            # The venv launcher can leave the actual Uvicorn process alive.
            subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                check=True, timeout=10,
            )
        else:
            process.terminate()
        process.wait(timeout=10)


class ReleaseDrill(unittest.TestCase):
    def test_metadata_backup_restart_restore(self):
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        headers = {"Authorization": "Bearer " + token}
        with tempfile.TemporaryDirectory() as tmp:
            original, backup, restored = [Path(tmp)/name for name in ("app.db","backup.db","restored.db")]
            env = {**os.environ, "DATABASE_URL": "sqlite:///" + original.as_posix(),
                   "REFYN_TOKEN_OWNERS": json.dumps({digest:"test-owner"})}
            with serve(env) as client:
                self.assertEqual(client.get("health/ready").status_code, 503)
            for _ in range(2):
                subprocess.run([sys.executable,"-m","alembic","upgrade","head"], cwd=ROOT, env=env, check=True)
            project_id, job_id = uuid4(), uuid4()
            engine = create_engine(env["DATABASE_URL"])
            with engine.begin() as db:
                db.execute(projects.insert().values(id=project_id,owner_id="test-owner",repository_url="https://github.com/fixture/example"))
                db.execute(jobs.insert().values(id=job_id,project_id=project_id,status="FAILED",stage="VERIFYING",
                                                attempts=1,created_at=datetime.now(timezone.utc)))
            engine.dispose()
            def verify(client):
                self.assertEqual(client.get("health/ready").status_code, 200)
                self.assertEqual(client.get("projects", headers=headers).json()[0]["id"], str(project_id))
                history = client.get(f"projects/{project_id}/jobs",headers=headers).json()
                self.assertEqual((history[0]["id"], history[0]["status"]), (str(job_id), "FAILED"))
                self.assertEqual(client.get(f"jobs/{job_id}/export",headers=headers).status_code,409)
            with serve(env) as client:
                verify(client)
                from concurrent.futures import ThreadPoolExecutor
                from statistics import quantiles
                from threading import Barrier

                barrier = Barrier(10)
                base_url = client.base_url

                def measure(_):
                    timings = []
                    with httpx.Client(base_url=base_url, trust_env=False) as probe:
                        self.assertEqual(probe.get("projects", headers=headers).status_code, 200)
                        barrier.wait(timeout=10)
                        for _ in range(10):
                            started = time.perf_counter()
                            response = probe.get("projects", headers=headers)
                            timings.append((time.perf_counter() - started) * 1000)
                            self.assertEqual(response.status_code, 200)
                    return timings

                with ThreadPoolExecutor(max_workers=10) as pool:
                    durations = [duration for batch in pool.map(measure, range(10)) for duration in batch]
                p95 = quantiles(durations, n=100, method="inclusive")[94]
                print(f"Local SQLite HTTP metadata p95: {p95:.2f} ms (100 requests, 10 clients)")
                copy_database(original, backup)
            with serve(env) as restarted:
                verify(restarted)
            copy_database(backup, restored)
            env["DATABASE_URL"] = "sqlite:///" + restored.as_posix()
            with serve(env) as recovered:
                verify(recovered)


def copy_database(source, destination):
    from contextlib import closing
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(destination)) as dst:
        src.backup(dst)
