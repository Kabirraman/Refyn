import hashlib
import secrets
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import create_engine

from backend.refyn.api import create_app, metadata, projects


class AuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        engine = create_engine("sqlite:///" + str(Path(directory.name) / "test.db"))
        self.addCleanup(engine.dispose)
        self.engine = engine
        metadata.create_all(engine)
        self.ids = [uuid4(), uuid4()]
        tokens = [secrets.token_urlsafe(32) for _ in self.ids]
        accounts = {}
        with engine.begin() as connection:
            for owner, token, project in zip(["alice", "bob"], tokens, self.ids):
                accounts[hashlib.sha256(token.encode()).hexdigest()] = owner
                connection.execute(projects.insert().values(id=project, owner_id=owner,
                                   repository_url=f"https://github.com/{owner}/example.git"))
        app = create_app(engine, accounts)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.auth = {"Authorization": "Bearer " + tokens[0]}

    async def test_authentication_precedes_routing(self):
        for path in ["projects", "projects/malformed", "unknown", "health/live/"]:
            response = await self.client.get("/api/v1/" + path)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["www-authenticate"], "Bearer")
        self.assertEqual((await self.client.get("/api/v1/health/live")).status_code, 200)
        self.assertEqual((await self.client.post("/api/v1/health/live")).status_code, 401)

    async def test_invalid_and_ambiguous_credentials(self):
        for headers in [[("Authorization", "Bearer " + "x" * 32)],
                        list(self.auth.items()) * 2, [("X-Owner", "alice")]]:
            response = await self.client.get("/api/v1/projects", headers=headers)
            self.assertEqual(response.status_code, 401)

    async def test_queries_enforce_owner(self):
        base = "/api/v1/projects"
        response = await self.client.get(base, headers=self.auth)
        self.assertEqual([p["id"] for p in response.json()], [str(self.ids[0])])
        for project, status in [(self.ids[0], 200), (self.ids[1], 404), (uuid4(), 404)]:
            response = await self.client.get(f"{base}/{project}", headers={**self.auth, "X-Owner": "bob"})
            self.assertEqual(response.status_code, status)
    async def test_readiness_exercises_schema(self):
        self.assertEqual((await self.client.get("/api/v1/health/ready")).status_code, 200)
        metadata.drop_all(self.engine)
        for path in ["health/ready", "projects"]:
            response = await self.client.get("/api/v1/" + path, headers=self.auth)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["request_id"], response.headers["x-request-id"])
            self.assertNotIn("SELECT", response.text)

    async def test_safe_errors_and_protected_schema(self):
        for path, headers, status in [("openapi.json", {}, 401), ("openapi.json", self.auth, 200),
                                      ("unknown", self.auth, 404), ("projects/no", self.auth, 422)]:
            response = await self.client.get("/api/v1/" + path, headers=headers)
            self.assertEqual(response.status_code, status)
            if status != 200:
                self.assertEqual(response.json()["request_id"], response.headers["x-request-id"])
    async def test_job_history_uses_owner_and_stored_status(self):
        from datetime import datetime, timezone
        from backend.refyn.api import jobs
        with self.engine.begin() as connection:
            for idx, status in enumerate(["RUNNING", "CANCELLED", "FAILED", "EXPORTED"]):
                connection.execute(jobs.insert().values(
                    id=uuid4(), project_id=self.ids[0], status=status, stage=status,
                    attempts=idx, created_at=datetime.now(timezone.utc), error_code=None))
        for project, expected in [(self.ids[0], 200), (self.ids[1], 404)]:
            reply = await self.client.get(f"/api/v1/projects/{project}/jobs", headers=self.auth)
            self.assertEqual(reply.status_code, expected)
            if expected == 200:
                self.assertEqual({j["status"] for j in reply.json()}, {"RUNNING","CANCELLED","FAILED","EXPORTED"})
    async def test_no_export_without_revision_evidence(self):
        from datetime import datetime, timezone
        from backend.refyn.api import jobs
        for status in ("FAILED", "CANCELLED", "REJECTED", "INTERRUPTED", "RUNNING",
                       "ANALYZED", "VERIFIED", "APPROVED", "EXPORTED"):
            with self.subTest(status=status):
                job_id = uuid4()
                with self.engine.begin() as conn:
                    conn.execute(jobs.insert().values(id=job_id, project_id=self.ids[0],
                        status=status, stage=status, attempts=1, created_at=datetime.now(timezone.utc)))
                url = f"/api/v1/jobs/{job_id}/export"
                response = await self.client.get(url, headers=self.auth, params={"approved":"true"})
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.headers["content-type"], "application/json")
                self.assertNotIn("content-disposition", response.headers)
                self.assertEqual((await self.client.get(url)).status_code, 401)
        with self.engine.begin() as conn:
            conn.execute(jobs.update().where(jobs.c.id == job_id).values(project_id=self.ids[1]))
        self.assertEqual((await self.client.get(url, headers=self.auth)).status_code, 404)
    async def test_readiness_requires_job_history_schema(self):
        from backend.refyn.api import jobs
        jobs.drop(self.engine)
        response = await self.client.get("/api/v1/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual((await self.client.get("/api/v1/health/live")).status_code, 200)


    async def test_delete_requires_owner_and_retains_audit(self):
        from sqlalchemy import select
        from backend.refyn.api import audit_events

        base = "/api/v1/projects/"
        self.assertEqual((await self.client.delete(base + str(self.ids[1]), headers=self.auth)).status_code, 404)
        path = base + str(self.ids[0])
        self.assertEqual((await self.client.delete(path, headers=self.auth)).status_code, 204)
        self.assertEqual((await self.client.get(path, headers=self.auth)).status_code, 404)
        self.assertEqual((await self.client.get(path + "/files", headers=self.auth)).status_code, 404)
        with self.engine.connect() as db:
            record = db.execute(select(audit_events)).one()
            self.assertEqual((record.actor, record.action), ("alice", "project_deleted"))

    async def test_benchmark_summary_uses_saved_measurements(self):
        response = await self.client.get("/api/v1/benchmarks", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        arms = response.json()["arms"]
        self.assertEqual(set(arms), {"ruff", "direct_llm", "refyn_hybrid"})
        for metrics in arms.values():
            self.assertGreaterEqual(metrics["fixtures"], 20)
            self.assertLessEqual(metrics["candidate_scans"], metrics["fixtures"])
            self.assertLessEqual(metrics["runtime_evaluated"], metrics["fixtures"])

    async def test_browser_session_expiry_and_csrf(self):
        from unittest.mock import patch

        async with httpx.AsyncClient(transport=self.client._transport, base_url="http://localhost") as browser:
            response = await browser.post("/api/v1/session", headers=self.auth)
            self.assertEqual(response.status_code, 200)
            self.assertIn("HttpOnly", response.headers["set-cookie"])
            self.assertIn("SameSite=strict", response.headers["set-cookie"])
            self.assertEqual((await browser.get("/api/v1/projects")).status_code, 200)
            self.assertEqual((await browser.delete("/api/v1/session")).status_code, 401)
            self.assertEqual((await browser.delete("/api/v1/session", headers={
                "X-Refyn-Session": "1", "Sec-Fetch-Site": "same-site",
            })).status_code, 401)
            with patch("backend.refyn.auth.time.time", return_value=10**10):
                self.assertEqual((await browser.get("/api/v1/session")).status_code, 401)
            self.assertEqual((await browser.delete("/api/v1/session", headers={
                "X-Refyn-Session": "1",
            })).status_code, 200)
            self.assertEqual((await browser.get("/api/v1/session")).status_code, 401)

    async def test_repository_approval_is_explicit_and_owner_scoped(self):
        from unittest.mock import patch
        from sqlalchemy import select
        from backend.refyn.api import repository_approvals

        route = "/api/v1/projects"
        body = {"repository_url": "https://github.com/example/new"}
        with patch("backend.refyn.analysis_api.allowlist", return_value=set()):
            self.assertEqual((await self.client.post(route, json=body, headers=self.auth)).status_code, 422)
            forbidden = {"repository_url": "https://github.com.example.org/example/new", "approve_for_analysis": True}
            self.assertEqual((await self.client.post(route, json=forbidden, headers=self.auth)).status_code, 422)
            self.assertEqual((await self.client.post(route, json={**body, "approve_for_analysis": True}, headers=self.auth)).status_code, 202)
        with self.engine.connect() as db:
            record = db.execute(select(repository_approvals)).one()
            self.assertEqual(record.owner_id, "alice")
            self.assertEqual(record.repository_url, "https://github.com/example/new.git")

    async def test_workspace_summary_excludes_other_operators(self):
        from datetime import datetime, timezone
        from backend.refyn.api import agent_runs, jobs

        stamp = datetime.now(timezone.utc)
        with self.engine.begin() as db:
            for project, status in zip(self.ids, ("SANDBOX_VERIFIED", "FAILED")):
                job = uuid4()
                db.execute(jobs.insert().values(
                    id=job, project_id=project, status=status, stage=status, attempts=1, created_at=stamp,
                ))
                db.execute(agent_runs.insert().values(job_id=job, consent_at=stamp, checkpoints=[], usage=[]))
        response = await self.client.get("/api/v1/workspace", headers=self.auth)
        self.assertEqual(response.status_code, 200)
        summary = response.json()
        self.assertEqual(summary["counts"], {"repositories":1,"runs":1,"verified":1,"review":1})
        self.assertEqual([repo["id"] for repo in summary["repositories"]], [str(self.ids[0])])
        self.assertEqual([item["status"] for item in summary["activity"]], ["SANDBOX_VERIFIED"])
