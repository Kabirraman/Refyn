"""Opt-in public-network acceptance test using the real clone, scanners, database and API."""

import hashlib
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4
import asyncio

import httpx
from sqlalchemy import create_engine

from alembic import command
from alembic.config import Config
from backend.refyn.api import create_app
from backend.refyn.worker import process_one


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["WORKSPACE_ROOT"] = str(Path(tmp) / "workspace")
        repository = os.getenv("REFYN_LIVE_REPOSITORY", "pypa/sampleproject")
        os.environ["REFYN_APPROVED_REPOS"] = repository
        engine = create_engine("sqlite:///" + str(Path(tmp) / "live.db"))
        os.environ["DATABASE_URL"] = engine.url.render_as_string(hide_password=False)
        command.upgrade(Config("alembic.ini"), "head")
        token = uuid4().hex
        app = create_app(
            engine, {hashlib.sha256(token.encode()).hexdigest(): "fixture"}
        )
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer " + token},
            ) as client:
                queued = await client.post(
                    "/api/v1/projects",
                    json={"repository_url": "https://github.com/" + repository},
                )
                queued.raise_for_status()
                project, job = queued.json()["project_id"], queued.json()["job_id"]
                process_one(engine)
                status = (await client.get(f"/api/v1/jobs/{job}")).json()
                if status["status"] != "ANALYZED":
                    raise RuntimeError(status["error_code"])
                analysis = (
                    await client.get(f"/api/v1/projects/{project}/analysis")
                ).json()
                report = await client.get(f"/api/v1/projects/{project}/analysis-report")
                report.raise_for_status()
                assert report.json()["report_type"] == "static_analysis"
                assert "attachment" in report.headers["content-disposition"]
                print(
                    analysis["snapshot"]["commit_sha"],
                    len(analysis["files"]),
                    "analyzed files",
                )
                print(
                    [
                        (file["path"], file["scan"]["status"])
                        for file in analysis["files"]
                        if file["scan"]
                    ]
                )
                print(
                    "Applicable safe Ruff modernization findings:",
                    sum(
                        len(file["scan"].get("safe_modernizations", []))
                        for file in analysis["files"]
                        if file["scan"]
                    ),
                )
                if os.getenv("REFYN_LIVE_MODERNIZATION") == "1":
                    os.environ["REFYN_EXECUTION_BACKEND"] = "pending"
                    if os.getenv("REFYN_SKIP_GEMINI_PROBE") != "1":
                        probe = await client.post(
                            "/api/v1/workspace/gemini/test", json={}
                        )
                        if not probe.is_success:
                            print(
                                "Connectivity probe:",
                                probe.status_code,
                                probe.json().get("code"),
                            )
                        probe.raise_for_status()
                        assert probe.json()["ok"] is True
                        print("Settings connectivity probe:", probe.json()["model"])

                    run = await client.post(
                        f"/api/v1/projects/{project}/runs",
                        json={"mode": "modernization", "allow_provider_source": True},
                    )
                    run.raise_for_status()
                    run_id = run.json()["job_id"]
                    process_one(engine)
                    result = (await client.get(f"/api/v1/jobs/{run_id}")).json()
                    workflow = (
                        await client.get(f"/api/v1/jobs/{run_id}/workflow")
                    ).json()
                    for _ in range(
                        min(2, int(os.getenv("REFYN_LIVE_RESUME_ATTEMPTS", "0")))
                    ):
                        if not workflow["resumable"]:
                            break
                        print(
                            "Resuming recoverable stage after",
                            result.get("error_code"),
                            flush=True,
                        )
                        time.sleep(5)
                        response = await client.post(f"/api/v1/jobs/{run_id}/resume")
                        response.raise_for_status()
                        process_one(engine)
                        result = (await client.get(f"/api/v1/jobs/{run_id}")).json()
                        workflow = (
                            await client.get(f"/api/v1/jobs/{run_id}/workflow")
                        ).json()
                    print("Modernization", result["status"], result.get("error_code"))
                    for checkpoint in workflow["checkpoints"]:
                        print(
                            "Stage",
                            checkpoint.get("event"),
                            checkpoint.get("status"),
                            "errors",
                            checkpoint.get("errors", []),
                        )
                    verification = (
                        await client.get(f"/api/v1/jobs/{run_id}/verification")
                    ).json()
                    print(
                        "Runtime verification:",
                        verification.get("verification_status"),
                        verification.get("runtime_pending"),
                    )

                    static = verification.get("candidate") or {}
                    print("Production findings:", static.get("static_summary"))
                    for path, details in static.get("cleanup", {}).items():
                        print(
                            "Ruff cleanup",
                            path,
                            details["passes"],
                            "before",
                            details["findings_before"],
                            "after",
                            details["findings_after"],
                            "introduced by patch",
                            [
                                f["rule"]
                                for f in details.get("introduced_by_patch") or []
                            ],
                            "resolved by cleanup",
                            [
                                f["rule"]
                                for f in details.get("resolved_by_cleanup") or []
                            ],
                        )
                    for path, comparisons in static.get("comparisons", {}).items():
                        print(
                            "Static deltas",
                            path,
                            {
                                tool: {
                                    key: [f["rule"] for f in result.get(key, [])]
                                    for key in ("resolved", "introduced")
                                }
                                for tool, result in comparisons.items()
                                if tool in {"ruff", "bandit"}
                            },
                        )
                    bundle = static.get("test_bundle_integrity") or {}
                    print(
                        "Frozen bundle:",
                        bundle.get("generated_file_count"),
                        bundle.get("verified"),
                    )
                    for group, diagnostics in static.get(
                        "test_diagnostics", {}
                    ).items():
                        print(
                            "Test diagnostics",
                            group,
                            "assertions",
                            len(diagnostics["assertion_warnings"]),
                            "other",
                            len(diagnostics["other_findings"]),
                        )
                    for checkpoint in workflow["checkpoints"]:
                        if (
                            checkpoint.get("event") == "analysis_agent"
                            and "analysis_summary" in checkpoint
                        ):
                            print("Analysis counts:", checkpoint["analysis_summary"])
                            break
                    for call in workflow["provider_calls"]:
                        print(
                            call["role"],
                            call["model"],
                            call.get("tokens"),
                            call.get("error_code"),
                            call.get("http_status"),
                            call.get("retry_delay_ms"),
                        )
                    if result["status"] == "NO_CHANGES_REQUIRED":
                        print(
                            "The unchanged sample produced no evidence-backed migration plan."
                        )
                        assert (
                            await client.get(f"/api/v1/jobs/{run_id}/export")
                        ).status_code == 409
                        return
                    if result["status"] != "VERIFICATION_PENDING":
                        raise SystemExit(1)
                    diff = (await client.get(f"/api/v1/jobs/{run_id}/diff")).json()
                    assert diff["revision_id"] and diff["diff"]
                    assert (
                        await client.get(f"/api/v1/jobs/{run_id}/export")
                    ).status_code == 409
        finally:
            engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
