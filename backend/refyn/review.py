"""Transactional human decisions and release of the exact verified bytes."""

import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Literal, TypedDict
from langgraph.graph import StateGraph, START, END
from langsmith import tracing_context
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .agents import read_mode_regression, read_tree, test_errors
from .verification import bundle_digest
from .agent_contracts import Execution
from .agent_service import load_snapshot
from .api import (
    approvals,
    agent_runs,
    imports,
    jobs,
    projects,
    source_files,
    workflow_events,
)
from .events import log_event
from .gemini import SECRET, WorkflowError
from .ingestion import snapshot_digest, relative_path
from .worker import workspace


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    revision_id: str = Field(min_length=1, max_length=80)
    explanation: str = Field(default="", max_length=2000)


class Conflict(Exception):
    pass


def owned(db, owner, job_id):
    return (
        db.execute(
            select(jobs)
            .join(projects)
            .where(
                projects.c.deleted_at.is_(None),
                projects.c.owner_id == owner,
                jobs.c.id == job_id,
            )
        )
        .mappings()
        .first()
    )


def move(db, job, allowed, target):
    if job["status"] not in allowed:
        raise Conflict("invalid_transition")
    result = db.execute(
        update(jobs)
        .where(jobs.c.id == job["id"], jobs.c.status == job["status"])
        .values(status=target, stage=target)
    )
    if result.rowcount != 1:
        raise Conflict("concurrent_transition")


def checkpoints(db, job):
    return (
        db.execute(
            select(agent_runs.c.checkpoints).where(agent_runs.c.job_id == job["id"])
        ).scalar_one_or_none()
        or []
    )


def bound_evidence(db, job):
    history = checkpoints(db, job)
    if (
        not history
        or history[-1].get("status") != "SANDBOX_VERIFIED"
        or history[-1].get("mode") == "multilanguage"
    ):
        raise Conflict("verification_required")
    s = history[-1]
    root = workspace()
    project = job["project_id"]
    home = root / "agent-runs" / str(job["id"])
    try:
        original_hash = db.execute(
            select(imports.c.complete_hash).where(imports.c.project_id == project)
        ).scalar_one_or_none()
        if (
            not original_hash
            or s["original_hash"] != original_hash
            or s["project_id"] != str(project)
            or s["job_id"] != str(job["id"])
        ):
            raise Conflict("snapshot_identity_mismatch")
        original = load_snapshot(root / str(project), original_hash)
        attempt = s["attempt"]
        if not 1 <= attempt <= 3 or attempt != job["attempts"]:
            raise Conflict("invalid_revision")
        files = read_tree(home / f"candidate-{attempt}")
        revision = snapshot_digest(files)
        bundle = bundle_digest(original, read_tree(home / "generated-tests"))
        if bundle_digest(files, read_tree(home / "generated-tests")) != bundle:
            raise Conflict("frozen_tests_changed")
        if (
            revision != s["candidate"]
            or bundle != s["test_hash"]
            or s["revision_id"] != f"{attempt}-{revision}"
            or original.keys() != files.keys()
            or revision == original_hash
            or s["errors"]
        ):
            raise Conflict("revision_evidence_mismatch")
        before = Execution.model_validate(s["baseline"])
        after = Execution.model_validate(s["verification"]["execution"])
        if (
            before.backend != "docker"
            or after.backend != "docker"
            or s.get("verification_status") != "SANDBOX_VERIFIED"
            or test_errors(before, "3.10", original_hash, bundle)
            or test_errors(after, "3.12", revision, bundle)
            or set(before.test_ids) != set(after.test_ids)
        ):
            raise Conflict("invalid_runtime_evidence")
        scans = s["verification"]["scans"]
        changed = {p for p in files if files[p] != original[p]}
        if set(scans) != changed or not changed <= {t["path"] for t in s["plan"]}:
            raise Conflict("static_evidence_missing")
        increased = False
        for path in changed:
            scan = scans[path]
            if any(
                scan["status"].get(tool) != "completed"
                for tool in ("ruff", "bandit", "radon")
            ):
                raise Conflict("static_evidence_missing")
            initial = db.execute(
                select(source_files.c.scan).where(
                    source_files.c.project_id == project, source_files.c.path == path
                )
            ).scalar_one_or_none()
            if not initial:
                raise Conflict("original_scan_missing")
            increased |= sum(b["complexity"] for b in scan["metrics"]["blocks"]) > sum(
                b["complexity"] for b in initial["metrics"]["blocks"]
            )
        signature = hashlib.sha256(
            json.dumps(s, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return s, files, signature, increased
    except (
        KeyError,
        ValueError,
        TypeError,
        OSError,
        WorkflowError,
        ValidationError,
    ) as exc:
        raise Conflict("artifact_or_evidence_invalid") from exc


def archive(files, state, approval):
    # Explicit source allowlist. Unclassified binary files, logs and configuration
    # remain in the immutable revision but do not enter a downloadable archive.
    extensions = {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".java",
        ".cpp",
        ".cc",
        ".cxx",
        ".hpp",
    }
    kept = {}
    for name, content in files.items():
        path = PurePosixPath(relative_path(name))
        if path.suffix.lower() not in extensions or any(
            p.startswith(".")
            or p.lower()
            in {"node_modules", "venv", "build", "dist", "logs", "__pycache__"}
            for p in path.parts
        ):
            continue
        text = content.decode("utf8")
        if SECRET.search(text) or any(
            k in path.name.lower() for k in ("secret", "credential", "private_key")
        ):
            raise Conflict("export_sensitive_source")
        kept[name] = content
    if not kept or sum(map(len, kept.values())) > 10 * 1024 * 1024:
        raise Conflict("export_size_or_content")
    manifest = {
        "revision_id": state["revision_id"],
        "full_snapshot_sha256": state["candidate"],
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(kept.items())},
    }
    report = {
        "reviewer": approval["reviewer"],
        "approved_at": approval["at"].isoformat(),
        "original_sha": state["original_sha"],
        "attempt": state["attempt"],
        "test_hash": state["test_hash"],
        "verification_evidence_sha256": approval["evidence_hash"],
        "verified_tests": state["verification"]["execution"]["passed"],
        "coverage": state["verification"]["execution"]["coverage"],
        "changed_files": sorted(state["verification"]["scans"]),
        "runtime_provenance": state.get("runtime_provenance"),
    }
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as result:
        for name, content in sorted(kept.items()):
            result.writestr("source/" + name, content)
        result.writestr("manifest.json", json.dumps(manifest, indent=2))
        result.writestr("report.json", json.dumps(report, indent=2))
    if buffer.tell() > 12 * 1024 * 1024:
        raise Conflict("export_size_or_content")
    return buffer.getvalue()


class ReviewState(TypedDict, total=False):
    action: Literal["approve", "reject", "export"]
    status: str
    revision_id: str
    content: bytes


def continue_review(db, job, owner, decision=None):
    """Resume only on an authenticated human request, within the caller's transaction."""
    job_id = job["id"]
    action = decision.decision if decision else "export"
    state, files, signature, increased = {}, {}, "", False

    def validate(command):
        nonlocal state, files, signature, increased
        target = {"approve": "APPROVED", "reject": "REJECTED", "export": "EXPORTED"}[
            command["action"]
        ]
        prior = (
            {"APPROVED", "EXPORTED"}
            if command["action"] == "export"
            else {"SANDBOX_VERIFIED"}
        )
        move(db, job, prior, target)
        state, files, signature, increased = bound_evidence(db, job)
        return {"status": target, "revision_id": state["revision_id"]}

    def record(command):
        if decision.revision_id != command["revision_id"]:
            raise Conflict("stale_revision")
        if (
            command["action"] == "approve"
            and increased
            and not decision.explanation.strip()
        ):
            raise Conflict("complexity_explanation_required")
        db.execute(
            approvals.insert().values(
                job_id=job_id,
                reviewer=owner,
                decision=decision.decision,
                revision_id=decision.revision_id,
                revision_hash=state["candidate"],
                bundle_hash=state["test_hash"],
                evidence_hash=signature,
                explanation=decision.explanation,
                at=datetime.now(timezone.utc),
            )
        )
        log_event(
            db,
            job_id,
            "human_review",
            command["status"],
            revision_id=decision.revision_id,
        )
        return {}

    def release(command):
        approval = (
            db.execute(select(approvals).where(approvals.c.job_id == job_id))
            .mappings()
            .first()
        )
        if not approval or approval["decision"] != "approve":
            raise Conflict("approval_missing")
        if (
            signature,
            state["candidate"],
            state["test_hash"],
            command["revision_id"],
        ) != (
            approval["evidence_hash"],
            approval["revision_hash"],
            approval["bundle_hash"],
            approval["revision_id"],
        ):
            raise Conflict("approval_invalidated")
        content = archive(files, state, approval)
        if job["status"] != "EXPORTED":
            log_event(
                db,
                job_id,
                "archive_exported",
                "EXPORTED",
                revision_id=command["revision_id"],
            )
        return {"content": content}

    graph = StateGraph(ReviewState)
    graph.add_node("validate_revision", validate)
    graph.add_node("human_decision", record)
    graph.add_node("export_archive", release)
    graph.add_edge(START, "validate_revision")
    graph.add_conditional_edges(
        "validate_revision",
        lambda s: "export_archive" if s["action"] == "export" else "human_decision",
    )
    graph.add_edge("human_decision", END)
    graph.add_edge("export_archive", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke({"action": action})


def install(app, engine, error):
    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return error(
            request,
            409,
            str(exc),
            "Action unavailable for this revision or workflow state",
        )

    @app.get("/api/v1/jobs/{job_id}/events")
    def events(job_id: UUID, request: Request):
        with engine.connect() as db:
            if not owned(db, request.state.owner, job_id):
                return error(request, 404, "job_not_found", "Job unavailable")
            return (
                db.execute(
                    select(workflow_events)
                    .where(workflow_events.c.job_id == job_id)
                    .order_by(workflow_events.c.id)
                )
                .mappings()
                .all()
            )

    @app.post("/api/v1/jobs/{job_id}/cancel", status_code=202)
    def cancel(job_id: UUID, request: Request):
        with engine.begin() as db:
            job = owned(db, request.state.owner, job_id)
            if not job:
                return error(request, 404, "job_not_found", "Job unavailable")
            if job["status"] != "CANCELLED":
                move(
                    db,
                    job,
                    {
                        "QUEUED",
                        "IMPORTING",
                        "ANALYZING",
                        "PLANNING",
                        "BASELINING",
                        "TRANSFORMING",
                        "VERIFYING",
                        "VERIFICATION_PENDING",
                        "QUEUED_VERIFY",
                        "QUEUED_VERIFY_REPAIR",
                        "QUEUED_RESUME",
                        "RESUMING",
                    },
                    "CANCELLED",
                )
                for table in (imports, agent_runs):
                    db.execute(
                        update(table)
                        .where(table.c.job_id == job_id)
                        .values(active_owner=None)
                    )
                log_event(db, job_id, "cancelled", "CANCELLED")
        return {"status": "CANCELLED"}

    @app.post("/api/v1/jobs/{job_id}/verify", status_code=202)
    def verify(job_id: UUID, request: Request, allow_repair: bool = False):
        from .api import users
        from .persistence import lock_owner

        with engine.begin() as db:
            lock_owner(db, users, request.state.owner)
            job = owned(db, request.state.owner, job_id)
            if not job:
                return error(request, 404, "job_not_found", "Job unavailable")
            locked = db.execute(
                update(projects)
                .where(
                    projects.c.id == job["project_id"], projects.c.deleted_at.is_(None)
                )
                .values(deleted_at=None)
            )
            if locked.rowcount != 1:
                raise Conflict("project_deleted")
            allowed = (
                set()
                if allow_repair
                else {"VERIFICATION_PENDING", "LOCAL_DEVELOPMENT_PASSED"}
            )
            if allow_repair and job["status"] in {"FAILED", "VERIFICATION_PENDING"}:
                history = db.execute(
                    select(agent_runs.c.checkpoints).where(
                        agent_runs.c.job_id == job_id
                    )
                ).scalar_one_or_none()
                final = history[-1] if history else {}
                if (
                    job["status"] == "VERIFICATION_PENDING"
                    and final.get("candidate")
                    and 1 <= job["attempts"] < 3
                    and any(
                        read_mode_regression(checkpoint)
                        and checkpoint.get("original_hash") == final.get("original_hash")
                        and checkpoint.get("test_hash") == final.get("test_hash")
                        for checkpoint in history or []
                    )
                ):
                    allowed.add("VERIFICATION_PENDING")
                if (
                    final.get("event") == "coordinator"
                    and final.get("baseline")
                    and (final.get("verification") or {}).get("execution")
                    and final.get("candidate")
                    and 1 <= job["attempts"] < 3
                ):
                    allowed.add("FAILED")
            queued = "QUEUED_VERIFY_REPAIR" if allow_repair else "QUEUED_VERIFY"
            move(db, job, allowed, queued)
            if db.execute(
                select(imports.c.job_id).where(
                    imports.c.active_owner == request.state.owner
                )
            ).first():
                raise Conflict("active_job")
            try:
                db.execute(
                    update(agent_runs)
                    .where(agent_runs.c.job_id == job_id)
                    .values(active_owner=request.state.owner, heartbeat=None)
                )
            except IntegrityError as exc:
                raise Conflict("active_job") from exc
            log_event(db, job_id, "verification_requested", queued)
        return {"status": queued}

    @app.post("/api/v1/jobs/{job_id}/approval")
    def approve(job_id: UUID, body: Decision, request: Request):
        with engine.begin() as db:
            job = owned(db, request.state.owner, job_id)
            if not job:
                return error(request, 404, "job_not_found", "Job unavailable")
            result = continue_review(db, job, request.state.owner, body)
        return {"status": result["status"], "revision_id": result["revision_id"]}

    @app.get("/api/v1/jobs/{job_id}/export")
    def export(job_id: UUID, request: Request):
        with engine.begin() as db:
            job = owned(db, request.state.owner, job_id)
            if not job:
                return error(request, 404, "job_not_found", "Job unavailable")
            content = continue_review(db, job, request.state.owner)["content"]
        return Response(
            content,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="refyn-{job_id}.zip"'
            },
        )
