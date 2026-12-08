"""Workflow integration with real Git/SQLite/Ruff and explicit model and runtime test doubles."""

import hashlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID
from unittest.mock import patch
from zipfile import ZipFile

import httpx
from git import Repo
from sqlalchemy import create_engine, update

from backend.refyn.api import create_app, metadata, agent_runs, jobs
from backend.refyn.worker import process_one
from tests.test_agents import ScriptedGemini, TestRunner


class FakeGemini(ScriptedGemini):
    def __init__(self, model=None):
        super().__init__()
        self.calls = []
        self.client = self
        self.context = 1000

    def close(self):
        pass


class WorkflowIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root / "git"
        self.db_url = "sqlite:///" + str(self.root / "metadata.db")
        self.engine = create_engine(self.db_url)
        self.addCleanup(self.engine.dispose)
        metadata.create_all(self.engine)
        with Repo.init(self.src) as repo:
            (self.src / "module.py").write_text(
                "from typing import List\ndef head(x: List[int]):\n    return x[0]\n",
                encoding="utf8",
            )
            (self.src / "client.js").write_text("const value = 1;", encoding="utf8")
            paths = ["module.py", "client.js"]
            # Exercise export filtering on the local receipt path. The Actions
            # transfer success fixture must contain only shareable artifacts.
            if self._testMethodName == "test_verified_approval_export_and_tampering":
                (self.src / ".env").write_text("EXAMPLE=private-fixture")
                paths.append(".env")
            repo.index.add(paths)
            repo.index.commit("Controlled integration fixture")
        self.accounts = {
            hashlib.sha256(t.encode()).hexdigest(): owner
            for t, owner in [("a" * 32, "alice"), ("b" * 32, "bob")]
        }
        self.client = self.new_client(self.engine)
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "REFYN_APPROVED_REPOS": "fixture/review",
                    "WORKSPACE_ROOT": str(self.root / "workspace"),
                    "REFYN_EXECUTION_BACKEND": "pending",
                },
            )
        )
        self.enterContext(
            patch("backend.refyn.repository.clone", return_value=self.src)
        )
        self.enterContext(patch("backend.refyn.agent_service.Gemini", FakeGemini))
        queued = await self.client.post(
            "/api/v1/projects",
            json={"repository_url": "https://github.com/fixture/review"},
        )
        self.project = queued.json()["project_id"]
        self.import_job = queued.json()["job_id"]
        self.assertTrue(process_one(self.engine))
        queued = await self.client.post(
            f"/api/v1/projects/{self.project}/runs",
            json={"mode": "modernization", "allow_provider_source": True},
        )
        self.job = queued.json()["job_id"]
        self.url = "/api/v1/jobs/" + self.job

    def new_client(self, engine):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(engine, self.accounts)),
            base_url="http://test",
            headers={"Authorization": "Bearer " + "a" * 32},
        )

    async def test_multilanguage_mode_persists_an_unreleasable_partial_revision(self):
        class StaticProvider(FakeGemini):
            def ask(inner, role, instruction, data, schema):
                if role == "analysis" and data["language"] != "python":
                    evidence = data["evidence"][0]
                    inner.js_reference = evidence["id"]
                    return schema.model_validate(
                        {
                            "items": [
                                {
                                    "path": "client.js",
                                    "line": evidence["line"],
                                    "evidence_id": evidence["id"],
                                    "recommendation": "Parenthesize the literal",
                                }
                            ]
                        }
                    )
                if role == "planner":
                    plan = super().ask(role, instruction, data, schema)
                    return schema.model_validate(
                        {
                            "tasks": [
                                plan.tasks[0].model_dump(),
                                {
                                    "id": "js",
                                    "priority": 2,
                                    "path": "client.js",
                                    "references": [inner.js_reference],
                                    "change": "Parenthesize the literal",
                                    "risk": "high",
                                    "dependencies": [],
                                    "testing": ["Compare the value"],
                                    "strategy": "contextual",
                                },
                            ]
                        }
                    )
                if role == "transformer" and data["path"] == "client.js":
                    raise AssertionError("High-risk task reached transformer")
                return super().ask(role, instruction, data, schema)

        self.assertEqual(
            (await self.client.post(self.url + "/cancel")).status_code, 202
        )
        run_path = f"/api/v1/projects/{self.project}/runs"
        mode = {"mode": "multilanguage"}
        denied = await self.client.post(
            run_path, json={**mode, "allow_provider_source": False}
        )
        self.assertEqual(denied.status_code, 422)
        run = await self.client.post(
            run_path, json={**mode, "allow_provider_source": True}
        )
        self.assertEqual(run.status_code, 202, run.text)
        route = "/api/v1/jobs/" + run.json()["job_id"]
        with (
            patch("backend.refyn.agent_service.Gemini", StaticProvider),
            patch(
                "backend.refyn.agent_service.configured_runner",
                side_effect=AssertionError("Static mode selected a runner"),
            ),
        ):
            self.assertTrue(process_one(self.engine))
        response = (await self.client.get(route + "/workflow")).json()
        self.assertEqual(
            response["status"], "PARTIAL_MODERNIZATION", response.get("error_code")
        )
        self.assertEqual(response["mode"], "multilanguage")
        self.assertFalse(response["capabilities"]["python"]["runtime_verification"])
        plan = (await self.client.get(route + "/plan")).json()
        self.assertEqual(plan["task_reviews"]["js"]["risk"], "high")
        self.assertIn("classified", plan["task_reviews"]["js"]["reason"])
        report = (await self.client.get(route + "/verification")).json()
        self.assertFalse(report["runtime_supported"])
        self.assertIsNone(report["candidate"]["execution"])
        self.assertEqual((await self.client.post(route + "/verify")).status_code, 409)
        approval = {
            "decision": "approve",
            "revision_id": report["revision_id"],
            "explanation": "review",
        }
        self.assertEqual(
            (await self.client.post(route + "/approval", json=approval)).status_code,
            409,
        )
        self.assertEqual((await self.client.get(route + "/export")).status_code, 409)

    async def pending(self):
        self.assertTrue(process_one(self.engine))
        report = (await self.client.get(self.url + "/workflow")).json()
        self.assertEqual(report["status"], "VERIFICATION_PENDING")
        self.assertIsNone(report["checkpoints"][-1]["verification"]["execution"])
        verification = (await self.client.get(self.url + "/verification")).json()
        self.assertEqual(verification["runtime_pending"], "runtime_backend_unavailable")
        self.assertIsNone(verification["baseline"])
        diff = (await self.client.get(self.url + "/diff")).json()
        self.assertIn("list[int]", diff["diff"])
        self.assertEqual(diff["revision_id"], verification["revision_id"])
        params = {"revision_id": diff["revision_id"]}
        response = await self.client.get(self.url + "/comparison", params=params)
        self.assertEqual(response.status_code, 200, response.text)
        (path,) = response.json()["files"]
        response = await self.client.get(
            self.url + "/comparison", params={**params, "path": path}
        )
        self.assertEqual(response.status_code, 200)
        pair = response.json()
        self.assertIn("list[int]", pair["candidate"])
        self.assertGreater(pair["added"], 0)
        self.assertGreater(pair["removed"], 0)
        return report["checkpoints"][-1]

    async def verified(self, backend="docker"):
        runner = TestRunner()
        runner.backend = backend
        candidate = await self.pending()
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        self.assertEqual(
            (await self.client.post(self.url + "/verify")).status_code, 202
        )
        # Fresh worker/database connection resumes the persisted candidate and frozen tests.
        engine = create_engine(self.db_url)
        try:
            with patch(
                "backend.refyn.agent_service.configured_runner",
                return_value=runner,
            ):
                self.assertTrue(process_one(engine))
        finally:
            engine.dispose()
        report = (await self.client.get(self.url + "/workflow")).json()
        self.assertEqual(
            report["status"],
            "SANDBOX_VERIFIED" if backend == "docker" else "LOCAL_DEVELOPMENT_PASSED",
        )
        state = report["checkpoints"][-1]
        self.assertEqual(
            (state["revision_id"], state["test_hash"]),
            (candidate["revision_id"], candidate["test_hash"]),
        )
        return state

    async def test_saved_revision_failure_requires_explicit_repair(self):
        candidate = await self.pending()
        from scripts.runner_review import review_draft

        with self.engine.connect() as db:
            drafts, evidence = review_draft(db, UUID(self.job), self.root / "workspace")
        self.assertEqual(evidence["revision_id"], candidate["revision_id"])
        self.assertEqual(evidence["bundle_sha256"], candidate["test_hash"])
        self.assertFalse(any(draft["manually_reviewed"] for draft in drafts))

        self.assertEqual(
            (await self.client.post(self.url + "/verify")).status_code, 202
        )
        runner = TestRunner(fail_until=1)
        with (
            patch("backend.refyn.agent_service.configured_runner", return_value=runner),
            patch(
                "backend.refyn.agent_service.Gemini",
                side_effect=AssertionError("unexpected Gemini call"),
            ),
        ):
            self.assertTrue(process_one(self.engine))
        report = (await self.client.get(self.url + "/verification")).json()
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual(report["attempt"], 1)
        self.assertIn("regression_failed", report["errors"])
        self.assertEqual(report["revision_id"], candidate["revision_id"])
        self.assertEqual(report["test_hash"], candidate["test_hash"])
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        repair = await self.client.post(self.url + "/verify?allow_repair=true")
        self.assertEqual(repair.json(), {"status": "QUEUED_VERIFY_REPAIR"})

    async def test_signed_actions_evidence_resumes_exact_candidate_without_gemini(self):
        from backend.refyn.actions_evidence import Evidence, decode_package, signed
        from scripts.runner_review import review_draft

        pending = await self.pending()
        package = self.root / "package"
        with self.engine.connect() as db:
            review_draft(
                db, UUID(self.job), self.root / "workspace", package_path=package
            )
        subject, original, candidate, tests = decode_package(package.read_bytes())
        self.assertEqual(subject.revision_id, pending["revision_id"])
        fake = TestRunner()
        evidence = Evidence(
            subject=subject,
            actions_repository="owner/refyn",
            commit="a" * 40,
            run_id="123",
            run_attempt="1",
            finished_at="2026-12-07T00:00:00Z",
            baseline_image="sha256:" + "b" * 64,
            candidate_image="sha256:" + "c" * 64,
            baseline=fake.execute("3.10", original, tests),
            candidate=fake.execute("3.12", candidate, tests),
        )
        key = bytes.fromhex("ac" * 32)
        (self.root / (self.job + ".json")).write_bytes(signed(evidence, key))
        self.assertEqual(
            (await self.client.post(self.url + "/verify")).status_code, 202
        )
        with (
            patch.dict(
                os.environ,
                {
                    "REFYN_EXECUTION_BACKEND": "docker_actions",
                    "REFYN_ACTIONS_REPOSITORY": "owner/refyn",
                    "REFYN_ACTIONS_EVIDENCE_DIR": str(self.root),
                    "REFYN_ACTIONS_EVIDENCE_KEY": key.hex(),
                },
            ),
            patch(
                "backend.refyn.agent_service.Gemini",
                side_effect=AssertionError("unexpected Gemini call"),
            ),
        ):
            self.assertTrue(process_one(self.engine))
        report = (await self.client.get(self.url + "/verification")).json()
        self.assertEqual(report["status"], "SANDBOX_VERIFIED")
        self.assertEqual(report["runtime_provenance"]["run_id"], "123")
        self.assertEqual(report["revision_id"], pending["revision_id"])
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        approval = {
            "decision": "approve",
            "revision_id": report["revision_id"],
            "explanation": "contract only",
        }
        self.assertEqual(
            (await self.client.post(self.url + "/approval", json=approval)).status_code,
            200,
        )
        response = await self.client.get(self.url + "/export")
        self.assertEqual(response.status_code, 200)
        with ZipFile(io.BytesIO(response.content)) as archive:
            self.assertEqual(
                json.loads(archive.read("report.json"))["runtime_provenance"]["run_id"],
                "123",
            )

    async def test_local_receipts_cannot_authorize_export(self):
        state = await self.verified("trusted_local")
        report = (await self.client.get(self.url + "/verification")).json()
        self.assertEqual(report["verification_status"], "LOCAL_DEVELOPMENT_PASSED")
        response = await self.client.post(
            self.url + "/approval",
            json={"decision": "approve", "revision_id": state["revision_id"]},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)

    async def test_verified_approval_export_and_tampering(self):
        state = await self.verified()
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        decision = {"decision": "approve", "revision_id": state["revision_id"]}
        self.assertEqual(
            (
                await self.client.post(
                    self.url + "/approval", json={**decision, "revision_id": "old"}
                )
            ).status_code,
            409,
        )
        self.assertEqual(
            (
                await self.client.post(
                    self.url + "/approval",
                    json=decision,
                    headers={"Authorization": "Bearer " + "b" * 32},
                )
            ).status_code,
            404,
        )
        self.assertEqual(
            (await self.client.post(self.url + "/approval", json=decision)).status_code,
            200,
        )
        response = await self.client.get(self.url + "/export")
        self.assertEqual(response.status_code, 200, response.text[:80])
        with ZipFile(io.BytesIO(response.content)) as z:
            self.assertIn(b"list[int]", z.read("source/module.py"))
            self.assertEqual(
                z.read("source/client.js"), (self.src / "client.js").read_bytes()
            )
            self.assertNotIn("source/.env", z.namelist())
            self.assertEqual(
                json.loads(z.read("manifest.json"))["full_snapshot_sha256"],
                state["candidate"],
            )
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 200)
        events = (await self.client.get(self.url + "/events")).json()
        self.assertEqual(sum(e["event"] == "archive_exported" for e in events), 1)
        (
            self.root
            / "workspace"
            / "agent-runs"
            / self.job
            / "candidate-1"
            / "module.py"
        ).write_text("changed")
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)

    async def test_rejection_and_cancel_are_durable(self):
        state = await self.verified()
        self.assertEqual(
            (
                await self.client.post(
                    self.url + "/approval",
                    json={"decision": "reject", "revision_id": state["revision_id"]},
                )
            ).status_code,
            200,
        )
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)

    async def test_cancel_queued_and_pending(self):
        await self.pending()
        self.assertEqual(
            (await self.client.post(self.url + "/cancel")).status_code, 202
        )
        self.assertEqual(
            (await self.client.post(self.url + "/verify")).status_code, 409
        )
        self.assertFalse(process_one(self.engine))
        self.assertEqual(
            (await self.client.get(self.url)).json()["status"], "CANCELLED"
        )
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        import_req = await self.client.post(
            "/api/v1/projects",
            json={"repository_url": "https://github.com/fixture/review"},
        )
        url = "/api/v1/jobs/" + import_req.json()["job_id"]
        self.assertEqual((await self.client.post(url + "/cancel")).status_code, 202)
        self.assertFalse(process_one(self.engine))

    async def test_expired_worker_never_replays_or_approves(self):
        with self.engine.begin() as db:
            db.execute(
                update(agent_runs)
                .where(agent_runs.c.job_id == UUID(self.job))
                .values(heartbeat=datetime.now(timezone.utc) - timedelta(hours=1))
            )
            db.execute(
                update(jobs)
                .where(jobs.c.id == UUID(self.job))
                .values(status="TRANSFORMING")
            )
        self.assertFalse(process_one(self.engine))
        job = (await self.client.get(self.url)).json()
        self.assertEqual((job["status"], job["stage"]), ("FAILED", "INTERRUPTED"))
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)

    async def test_retry_is_owner_scoped_and_creates_a_fresh_job(self):
        from backend.refyn.gemini import WorkflowError

        body = {
            "mode": "modernization",
            "allow_provider_source": True,
            "provider_model": "gemini-3.5-flash-lite",
        }
        self.assertEqual(
            (await self.client.post(self.url + "/retry", json=body)).status_code, 409
        )
        with patch(
            "backend.refyn.agent_service.Gemini",
            side_effect=WorkflowError("provider_model_not_found"),
        ):
            self.assertTrue(process_one(self.engine))
        old = (await self.client.get(self.url + "/workflow")).json()
        self.assertEqual(old["error_code"], "provider_model_not_found")
        self.assertIn("unavailable", old["error_message"])
        response = await self.client.post(
            self.url + "/retry",
            headers={"Authorization": "Bearer " + "b" * 32},
            json=body,
        )
        self.assertEqual(response.status_code, 404)
        response = await self.client.post(
            self.url + "/retry", json={**body, "allow_provider_source": False}
        )
        self.assertEqual(response.status_code, 422)
        response = await self.client.post(self.url + "/retry", json=body)
        self.assertEqual(response.status_code, 202)
        new = response.json()["job_id"]
        self.assertNotEqual(new, self.job)
        current = (await self.client.get(f"/api/v1/jobs/{new}/workflow")).json()
        self.assertEqual(current["provider_model"], body["provider_model"])
        self.assertEqual(current["status"], "QUEUED")
        self.assertEqual(
            (await self.client.get(self.url + "/workflow")).json()["status"], "FAILED"
        )

    async def test_no_changes_persists_as_terminal_and_releases_owner(self):
        from backend.refyn.agents import Workflow
        from sqlalchemy import select

        def completed_analysis(_workflow, _state):
            return {"status": "NO_CHANGES_REQUIRED", "recommendations": []}

        with patch.object(Workflow, "analysis_agent", completed_analysis):
            self.assertTrue(process_one(self.engine))
        workflow = (await self.client.get(self.url + "/workflow")).json()
        self.assertEqual(workflow["status"], "NO_CHANGES_REQUIRED")
        self.assertIsNone(workflow["error_code"])
        self.assertEqual(
            workflow["message"],
            "Analysis completed. No applicable modernization changes were identified.",
        )
        report = (await self.client.get(self.url + "/verification")).json()
        self.assertEqual(report["verification_status"], "NOT_REQUIRED")
        self.assertIsNone(report["revision_id"])
        self.assertEqual((await self.client.get(self.url + "/export")).status_code, 409)
        with self.engine.connect() as db:
            owner = db.execute(
                select(agent_runs.c.active_owner).where(
                    agent_runs.c.job_id == UUID(self.job)
                )
            ).one()
            self.assertIsNone(owner.active_owner)

    async def test_resume_reuses_analysis_and_plan_after_provider_outage(self):
        from backend.refyn.gemini import WorkflowError
        from sqlalchemy import select

        roles = []
        selected_models = []
        fail = True

        class InterruptedProvider(FakeGemini):
            def __init__(inner, model=None):
                super().__init__(model)
                selected_models.append(model)

            def ask(inner, role, instruction, data, schema):
                roles.append(role)
                inner.calls.append({"role": role, "tokens": 3, "latency_ms": 5})
                if fail and role == "test_engineer":
                    raise WorkflowError("provider_unavailable")
                # The scripted provider normally remembers the recommendation ID.
                # A fresh provider has no memory. The frozen plan carries the ID now.
                return super().ask(role, instruction, data, schema)

        with patch("backend.refyn.agent_service.Gemini", InterruptedProvider):
            self.assertTrue(process_one(self.engine))
            failed = (await self.client.get(self.url + "/workflow")).json()
            self.assertEqual(failed["status"], "FAILED", failed.get("error_code"))
            self.assertTrue(failed["resumable"])
            self.assertEqual(roles, ["analysis", "planner", "test_engineer"])
            response = await self.client.post(
                self.url + "/resume", headers={"Authorization": "Bearer " + "b" * 32}
            )
            self.assertEqual(response.status_code, 404)
            self.assertEqual(
                (
                    await self.client.post(
                        self.url + "/resume",
                        json={"provider_model": "gemini-3.5-flash"},
                    )
                ).status_code,
                202,
            )
            self.assertEqual(
                (await self.client.post(self.url + "/resume")).status_code, 409
            )
            fail = False
            self.assertTrue(process_one(self.engine))
        complete = (await self.client.get(self.url + "/workflow")).json()
        self.assertEqual(
            complete["status"], "VERIFICATION_PENDING", complete.get("error_code")
        )
        self.assertEqual(selected_models[-1], "gemini-3.5-flash")
        self.assertEqual(complete["provider_model"], "gemini-3.5-flash")
        self.assertEqual(roles.count("analysis"), 1)
        self.assertEqual(roles.count("planner"), 1)
        self.assertEqual(roles.count("test_engineer"), 2)
        self.assertEqual(complete["provider_calls"][:3], failed["provider_calls"])
        self.assertEqual(complete["metrics"]["measured_tokens"], len(roles) * 3)
        with self.engine.connect() as db:
            attempts = db.execute(
                select(jobs.c.attempts).where(jobs.c.id == UUID(self.job))
            ).scalar_one()
            self.assertEqual(attempts, 1)
