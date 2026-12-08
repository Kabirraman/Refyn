import unittest
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

import httpx
from sqlalchemy import create_engine, select

from backend.refyn.api import create_app, imports, jobs, metadata


class ImportRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_persists_scope_and_preserves_old_job(self):
        with TemporaryDirectory() as folder:
            engine = create_engine(
                "sqlite:///" + folder.replace(chr(92), "/") + "/test.db"
            )
            self.addCleanup(engine.dispose)
            metadata.create_all(engine)
            from hashlib import sha256
            from uuid import UUID

            token = "fixture-import-test-token-0123456789"
            app = create_app(engine, {sha256(token.encode()).hexdigest(): "fixture"})
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer " + token},
            ) as client:
                body = {
                    "repository_url": "https://github.com/fixture/scope",
                    "approve_for_analysis": True,
                    "scope": {"files": ["src/a.ts"], "languages": ["typescript"]},
                }
                plan = await client.post("/api/v1/imports/preflight", json=body)
                self.assertEqual(plan.status_code, 200)
                self.assertEqual(plan.json()["scope"]["files"], ["src/a.ts"])
                response = await client.post("/api/v1/projects", json=body)
                self.assertEqual(response.status_code, 202)
                original = response.json()
                job_id = UUID(original["job_id"])
                with engine.begin() as db:
                    db.execute(
                        jobs.update().where(jobs.c.id == job_id).values(status="FAILED")
                    )
                    db.execute(
                        imports.update()
                        .where(imports.c.job_id == job_id)
                        .values(
                            active_owner=None, claimed_at=datetime.now(timezone.utc)
                        )
                    )
                response = await client.post(f"/api/v1/imports/{job_id}/retry")
                self.assertEqual(response.status_code, 202, response.text)
                retry = response.json()
                self.assertNotEqual(retry["job_id"], original["job_id"])
                with engine.connect() as db:
                    stored = db.execute(
                        select(imports.c.scope).where(
                            imports.c.job_id == UUID(retry["job_id"])
                        )
                    ).scalar_one()
                    self.assertEqual(stored["files"], ["src/a.ts"])
                    self.assertEqual(
                        db.execute(
                            select(jobs.c.status).where(jobs.c.id == job_id)
                        ).scalar_one(),
                        "FAILED",
                    )
            engine.dispose()
