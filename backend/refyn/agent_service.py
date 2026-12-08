import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .verification import report_status
from .agents import Workflow, read_mode_regression
from .events import log_event
from .leases import heartbeat
from .runners import configured_runner
from .gemini import (
    Gemini,
    MODEL_PATTERN,
    PROVIDER_MESSAGES,
    RECOVERABLE_PROVIDER_ERRORS,
    WorkflowError,
    configured_model,
)
from .ingestion import relative_path, snapshot_digest
from .api import jobs, projects, source_files, imports, agent_runs, evidence_tables
from .persistence import lock_owner, persist_evidence
from .api import users


class RunRequest(BaseModel):
    mode: Literal["modernization", "multilanguage"]
    allow_provider_source: StrictBool
    provider_model: str | None = Field(default=None, pattern=MODEL_PATTERN)


class ResumeRequest(BaseModel):
    provider_model: str | None = Field(default=None, pattern=MODEL_PATTERN)


RESUMABLE_STAGES = {
    "analysis_agent": ("analysis", None),
    "planning_agent": ("planning", "analysis_agent"),
    "test_agent": ("generate_tests", "planning_agent"),
    "transformation_agent": ("transform", None),
}

PATCH_ERRORS = {
    "invalid_patch_target": "An edit did not uniquely match the planned file. No revision was created for this attempt.",
    "overlapping_patch_edits": "Two edits overlap on the same source range. No revision was created for this attempt.",
    "candidate_contains_sensitive_change": "A proposed edit involved security-sensitive code. Review the migration plan before changing this file manually.",
}


def resume_checkpoint(history, error_code):
    if (
        error_code
        not in RECOVERABLE_PROVIDER_ERRORS
        | {"high_risk_candidate_requires_manual_changes"}
        or not history
    ):
        return None
    failed = history[-1]
    route = RESUMABLE_STAGES.get(failed.get("event"))
    if not route or failed.get("status") != "FAILED":
        return None
    start, predecessor = route
    if start == "analysis":
        return start, {"status": "ANALYZING", "attempt": 0, "errors": []}
    previous = next(
        (state for state in reversed(history[:-1]) if state.get("status") != "FAILED"),
        None,
    )
    if previous is None or (predecessor and previous.get("event") != predecessor):
        return None
    if start == "transform" and (
        previous.get("event") not in {"baseline", "coordinator"}
        or not previous.get("test_hash")
    ):
        return None
    return start, previous


def install(app, engine, error):
    @app.post("/api/v1/projects/{project_id}/runs", status_code=202)
    def submit(project_id: UUID, body: RunRequest, request: Request):
        owner = request.state.owner
        try:
            model = configured_model(body.provider_model)
        except WorkflowError as exc:
            return error(request, 422, str(exc), PROVIDER_MESSAGES[str(exc)])
        with engine.begin() as db:
            lock_owner(db, users, owner)
            project = db.execute(
                update(projects)
                .where(
                    projects.c.id == project_id,
                    projects.c.owner_id == owner,
                    projects.c.deleted_at.is_(None),
                )
                .values(deleted_at=None)
                .returning(projects.c.id)
            ).first()
            if not project:
                return error(request, 404, "project_not_found", "Project unavailable")
            if not body.allow_provider_source:
                return error(
                    request,
                    422,
                    "provider_consent_required",
                    "Authorize sending scoped source context to Gemini",
                )
            original = db.execute(
                select(imports.c.complete_hash, jobs.c.status)
                .join(jobs, imports.c.job_id == jobs.c.id)
                .where(imports.c.project_id == project_id)
            ).first()
            if (
                not original
                or original.status != "ANALYZED"
                or not original.complete_hash
            ):
                return error(
                    request,
                    409,
                    "complete_import_required",
                    "Import and analyze a complete repository snapshot first",
                )
            if not db.execute(
                select(source_files.c.path)
                .where(
                    source_files.c.project_id == project_id,
                    (source_files.c.language == "python")
                    if body.mode == "modernization"
                    else source_files.c.language.in_(
                        ("python", "javascript", "typescript", "java", "cpp")
                    ),
                )
                .limit(1)
            ).first():
                return error(
                    request,
                    422,
                    "unsupported_modernization",
                    "Indexed source is required for the selected modernization mode",
                )
            if db.execute(
                select(imports.c.job_id).where(imports.c.active_owner == owner)
            ).first():
                return error(
                    request, 429, "active_job", "An owner job is already active"
                )
            job_id = uuid4()
            now = datetime.now(timezone.utc)
            try:
                with db.begin_nested():
                    db.execute(
                        jobs.insert().values(
                            id=job_id,
                            project_id=project_id,
                            status="QUEUED",
                            stage="QUEUED",
                            attempts=0,
                            created_at=now,
                        )
                    )
                    db.execute(
                        agent_runs.insert().values(
                            job_id=job_id,
                            active_owner=owner,
                            consent_at=now,
                            checkpoints=[],
                            usage=[],
                            provider_model=model,
                            mode=body.mode,
                        )
                    )
            except IntegrityError:
                return error(
                    request, 429, "active_job", "An owner job is already active"
                )
            log_event(
                db,
                job_id,
                "modernization_requested",
                "QUEUED",
                project_id=str(project_id),
            )
        return {"job_id": job_id, "project_id": project_id}

    @app.post("/api/v1/jobs/{job_id}/retry", status_code=202)
    def retry(job_id: UUID, body: RunRequest, request: Request):
        with engine.connect() as db:
            previous = db.execute(
                select(jobs.c.project_id, jobs.c.status)
                .select_from(agent_runs.join(jobs).join(projects))
                .where(
                    jobs.c.id == job_id,
                    projects.c.owner_id == request.state.owner,
                    projects.c.deleted_at.is_(None),
                )
            ).first()
        if previous is None:
            return error(request, 404, "job_not_found", "Modernization run unavailable")
        if previous.status != "FAILED":
            return error(
                request,
                409,
                "job_not_retryable",
                "Only failed modernization runs can be retried",
            )
        return submit(previous.project_id, body, request)

    @app.post("/api/v1/jobs/{job_id}/resume", status_code=202)
    def resume_job(job_id: UUID, request: Request, body: ResumeRequest | None = None):
        owner = request.state.owner
        with engine.begin() as db:
            lock_owner(db, users, owner)
            row = db.execute(
                select(
                    jobs.c.status,
                    jobs.c.error_code,
                    jobs.c.project_id,
                    agent_runs.c.checkpoints,
                )
                .select_from(agent_runs.join(jobs).join(projects))
                .where(
                    jobs.c.id == job_id,
                    projects.c.owner_id == owner,
                    projects.c.deleted_at.is_(None),
                )
            ).first()
            if row is None:
                return error(
                    request, 404, "job_not_found", "Modernization run unavailable"
                )
            if row.status != "FAILED" or not resume_checkpoint(
                row.checkpoints, row.error_code
            ):
                return error(
                    request,
                    409,
                    "job_not_resumable",
                    "No recoverable agent checkpoint for this run",
                )
            if not db.execute(
                update(projects)
                .where(projects.c.id == row.project_id, projects.c.deleted_at.is_(None))
                .values(deleted_at=None)
            ).rowcount:
                return error(request, 404, "project_not_found", "Project unavailable")
            if any(
                db.execute(
                    select(table.c.job_id).where(table.c.active_owner == owner)
                ).first()
                for table in (imports, agent_runs)
            ):
                return error(
                    request, 429, "active_job", "An owner job is already active"
                )
            claimed = db.execute(
                update(jobs)
                .where(jobs.c.id == job_id, jobs.c.status == "FAILED")
                .values(status="QUEUED_RESUME", stage="QUEUED_RESUME")
            )
            if not claimed.rowcount:
                return error(
                    request, 409, "job_not_resumable", "The run already changed state"
                )
            updates = {"active_owner": owner, "heartbeat": None}
            if body and body.provider_model:
                updates["provider_model"] = body.provider_model
            db.execute(
                update(agent_runs)
                .where(agent_runs.c.job_id == job_id)
                .values(**updates)
            )
            log_event(
                db,
                job_id,
                "resume_requested",
                "QUEUED_RESUME",
                provider_model=updates.get("provider_model"),
            )
        return {"job_id": job_id, "status": "QUEUED_RESUME"}

    def history(job_id, request):
        with engine.connect() as db:
            return db.execute(
                select(
                    agent_runs.c.checkpoints,
                    agent_runs.c.usage,
                    jobs.c.status,
                    jobs.c.error_code,
                    agent_runs.c.provider_model,
                    agent_runs.c.mode,
                )
                .select_from(agent_runs.join(jobs).join(projects))
                .where(
                    jobs.c.id == job_id,
                    projects.c.deleted_at.is_(None),
                    projects.c.owner_id == request.state.owner,
                )
            ).first()

    @app.get("/api/v1/jobs/{job_id}/workflow")
    def workflow(job_id: UUID, request: Request):
        row = history(job_id, request)
        if row is None:
            return error(request, 404, "job_not_found", "Job unavailable")
        from .intelligence import ADAPTERS

        return {
            "status": row.status,
            "mode": row.mode,
            "capabilities": {
                name: {
                    "candidate_transformation": name == "python"
                    or row.mode == "multilanguage",
                    "deterministic_cleanup": name == "python",
                    "runtime_verification": adapter.runtime_verification
                    and row.mode == "modernization",
                    "scanners": adapter.scanners,
                }
                for name, adapter in ADAPTERS.items()
            },
            "provider_model": row.provider_model,
            "error_code": row.error_code,
            "resumable": row.status == "FAILED"
            and resume_checkpoint(row.checkpoints, row.error_code) is not None,
            "error_message": PROVIDER_MESSAGES.get(row.error_code)
            or PATCH_ERRORS.get(row.error_code),
            "message": "Analysis completed. No applicable modernization changes were identified."
            if row.status == "NO_CHANGES_REQUIRED"
            else None,
            "checkpoints": row.checkpoints,
            "provider_calls": row.usage,
            "metrics": {
                "measured_tokens": sum(
                    x["tokens"] for x in row.usage if x.get("tokens") is not None
                ),
                "unmetered_calls": sum(x.get("tokens") is None for x in row.usage),
                "provider_latency_ms": sum(x.get("latency_ms", 0) for x in row.usage),
                "stage_elapsed_ms": sum(
                    s.get("stage_elapsed_ms", 0) for s in row.checkpoints
                ),
            },
        }

    @app.get("/api/v1/jobs/{job_id}/diff")
    def diff(job_id: UUID, request: Request):
        row = history(job_id, request)
        if row is None:
            return error(request, 404, "job_not_found", "Job unavailable")
        revision = next(
            (s for s in reversed(row.checkpoints) if s.get("revision_id")), {}
        )
        return {
            "status": row.status,
            "revision_id": revision.get("revision_id"),
            "candidate_hash": revision.get("candidate"),
            "diff": revision.get("diff"),
        }

    @app.get("/api/v1/jobs/{job_id}/comparison")
    def comparison(
        job_id: UUID, revision_id: str, request: Request, path: str | None = None
    ):
        from .agents import read_tree
        from .intelligence import language_of

        from .worker import workspace
        from difflib import SequenceMatcher

        row = history(job_id, request)
        if row is None:
            return error(request, 404, "job_not_found", "Job unavailable")
        revision = next(
            (
                s
                for s in reversed(row.checkpoints)
                if s.get("revision_id") == revision_id
            ),
            None,
        )
        if revision is None:
            return error(request, 404, "revision_not_found", "Revision unavailable")
        try:
            project_id = UUID(revision["project_id"])
            attempt = revision["attempt"]
            if not isinstance(attempt, int) or not 1 <= attempt <= 3:
                raise ValueError
            root = workspace()
            original = load_snapshot(root / str(project_id), revision["original_hash"])
            candidate = read_tree(
                root / "agent-runs" / str(job_id) / f"candidate-{attempt}"
            )
            if (
                snapshot_digest(candidate) != revision["candidate"]
                or original.keys() != candidate.keys()
            ):
                raise ValueError
        except (OSError, ValueError, KeyError, WorkflowError):
            return error(
                request, 409, "artifact_unavailable", "Revision failed integrity checks"
            )
        files = [name for name in sorted(original) if original[name] != candidate[name]]
        if path is None:
            return {"files": files}
        if path not in files:
            return error(request, 404, "file_not_found", "Changed file unavailable")
        before, after = original[path].decode(), candidate[path].decode()
        changes = SequenceMatcher(
            None, before.splitlines(keepends=True), after.splitlines(keepends=True)
        ).get_opcodes()
        return {
            "original": before,
            "candidate": after,
            "language": language_of(path),
            "added": sum(j2 - j1 for tag, _, _, j1, j2 in changes if tag != "equal"),
            "removed": sum(i2 - i1 for tag, i1, i2, _, _ in changes if tag != "equal"),
        }

    @app.get("/api/v1/jobs/{job_id}/verification")
    def verification(job_id: UUID, request: Request):
        row = history(job_id, request)
        if row is None:
            return error(request, 404, "job_not_found", "Job unavailable")
        state = row.checkpoints[-1] if row.checkpoints else {}
        return {
            "status": row.status,
            "revision_id": state.get("revision_id"),
            "attempt": state.get("attempt", 0),
            "test_hash": state.get("test_hash"),
            "verification_status": report_status(state, row.status),
            "test_bundle": state.get("bundle_manifest"),
            "original_hash": state.get("original_hash"),
            "candidate_hash": state.get("candidate"),
            "diff": state.get("diff"),
            "failure_evidence": state.get("failures", []),
            "attempts": [
                {
                    "attempt": c.get("attempt"),
                    "revision_id": c.get("revision_id"),
                    "errors": c.get("errors"),
                    "verification": c.get("verification"),
                }
                for c in row.checkpoints
                if c.get("event") == "coordinator"
            ],
            "baseline": state.get("baseline") or None,
            "candidate": state.get("verification"),
            "errors": state.get("errors", []),
            "runtime_pending": state.get("runtime_pending") or None,
            "runtime_provenance": state.get("runtime_provenance"),
            "runtime_supported": state.get(
                "runtime_supported", row.mode != "multilanguage"
            ),
            "test_recommendations": state.get("test_recommendations", []),
        }

    @app.get("/api/v1/jobs/{job_id}/plan")
    def plan(job_id: UUID, request: Request):
        row = history(job_id, request)
        if row is None:
            return error(request, 404, "job_not_found", "Job unavailable")
        return {
            "status": row.status,
            "task_reviews": (
                row.checkpoints[-1].get("task_reviews", {}) if row.checkpoints else {}
            ),
            "tasks": next(
                (s["plan"] for s in reversed(row.checkpoints) if "plan" in s), []
            ),
        }


def load_snapshot(source, expected_hash):
    if (
        source.resolve() != source
        or (source / "inventory.json").resolve().parent != source
    ):
        raise WorkflowError("snapshot_link")
    inventory = json.loads((source / "inventory.json").read_text(encoding="utf8"))
    result = {}
    for name, digest in inventory.items():
        relative_path(name)
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise WorkflowError("invalid_blob_hash")
        blob = source / digest
        if blob.resolve() != blob:
            raise WorkflowError("snapshot_link")
        data = blob.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise WorkflowError("original_integrity_failure")
        result[name] = data
    if snapshot_digest(result) != expected_hash:
        raise WorkflowError("original_integrity_failure")
    return result


def process_agent(engine):
    from .worker import workspace

    now = datetime.now(timezone.utc)
    with engine.begin() as db:
        expired = select(agent_runs.c.job_id).where(
            agent_runs.c.active_owner.is_not(None),
            agent_runs.c.heartbeat < now - timedelta(minutes=16),
        )
        if db.dialect.name == "postgresql":
            expired = expired.join(
                jobs, jobs.c.id == agent_runs.c.job_id
            ).with_for_update(skip_locked=True, of=jobs)
        expired = db.execute(expired).scalars().all()
        for stale in expired:
            log_event(db, stale, "worker_lease_expired", "FAILED")
        db.execute(
            update(jobs)
            .where(jobs.c.id.in_(expired))
            .values(
                status="FAILED", stage="INTERRUPTED", error_code="worker_interrupted"
            )
        )
        db.execute(
            update(agent_runs)
            .where(agent_runs.c.job_id.in_(expired))
            .values(active_owner=None)
        )
        pending = (
            select(
                jobs.c.id,
                jobs.c.project_id,
                jobs.c.status,
                jobs.c.error_code,
                agent_runs.c.mode,
                agent_runs.c.checkpoints,
                agent_runs.c.usage,
                agent_runs.c.active_owner,
                agent_runs.c.provider_model,
            )
            .join(agent_runs)
            .where(
                jobs.c.status.in_(
                    ["QUEUED", "QUEUED_VERIFY", "QUEUED_VERIFY_REPAIR", "QUEUED_RESUME"]
                )
            )
            .order_by(jobs.c.created_at)
            .limit(1)
        )
        if db.dialect.name == "postgresql":
            pending = pending.with_for_update(skip_locked=True, of=jobs)
        job = db.execute(pending).first()
        if not job:
            return False
        claimed_status = {
            "QUEUED_VERIFY": "BASELINING",
            "QUEUED_VERIFY_REPAIR": "BASELINING",
            "QUEUED_RESUME": "RESUMING",
        }.get(job.status, "ANALYZING")
        if (
            db.execute(
                update(jobs)
                .where(jobs.c.id == job.id, jobs.c.status == job.status)
                .values(
                    status=claimed_status,
                    stage="CLAIMED",
                )
            ).rowcount
            != 1
        ):
            return False
        log_event(
            db,
            job.id,
            "worker_claimed",
            claimed_status,
        )
        db.execute(
            update(agent_runs)
            .where(agent_runs.c.job_id == job.id)
            .values(heartbeat=now)
        )
    provider = None
    history = list(job.checkpoints)
    previous_usage = list(job.usage)
    resume = (
        next(
            (
                s
                for s in reversed(history)
                if s["status"] in {"VERIFICATION_PENDING", "LOCAL_DEVELOPMENT_PASSED"}
            ),
            None,
        )
        if job.status in {"QUEUED_VERIFY", "QUEUED_VERIFY_REPAIR"}
        else None
    )
    start_at = None
    if job.status == "QUEUED_VERIFY_REPAIR" and resume and any(
        read_mode_regression(checkpoint)
        and checkpoint.get("original_hash") == resume.get("original_hash")
        and checkpoint.get("test_hash") == resume.get("test_hash")
        for checkpoint in history
    ):
        resume, start_at = {**resume, "read_mode_repair": True}, "transform"
    if (
        job.status == "QUEUED_VERIFY_REPAIR"
        and start_at is None
        and history
        and history[-1].get("status") == "FAILED"
    ):
        resume, start_at = history[-1], "transform"
    continuation = (
        resume_checkpoint(history, job.error_code)
        if job.status == "QUEUED_RESUME"
        else None
    )
    if continuation:
        start_at, resume = continuation
    deadline = time.monotonic() + 900

    def save(state, calls):
        if time.monotonic() > deadline and state["status"] != "FAILED":
            raise WorkflowError("job_deadline")
        stamp = datetime.now(timezone.utc)
        history.append({**state, "at": stamp.isoformat()})
        status = state["status"]
        finished = status in {
            "NO_CHANGES_REQUIRED",
            "FAILED",
            "SANDBOX_VERIFIED",
            "LOCAL_DEVELOPMENT_PASSED",
            "VERIFICATION_PENDING",
            "STATIC_REVIEW_READY",
            "MANUAL_REVIEW_REQUIRED",
            "PARTIAL_MODERNIZATION",
        }
        with engine.begin() as db:
            db.execute(select(jobs.c.id).where(jobs.c.id == job.id).with_for_update())
            vals = {"checkpoints": history, "usage": list(calls), "heartbeat": stamp}
            if finished:
                vals["active_owner"] = None
            changed = db.execute(
                update(agent_runs)
                .where(
                    agent_runs.c.job_id == job.id,
                    agent_runs.c.active_owner.is_not(None),
                )
                .values(**vals)
            )
            if changed.rowcount == 0:
                raise WorkflowError("job_interrupted")
            persist_evidence(db, evidence_tables, job.id, state, len(history))
            log_event(
                db,
                job.id,
                state.get("event", status),
                status,
                attempt=state.get("attempt", 0),
                latency_ms=state.get("stage_elapsed_ms"),
                errors=state.get("errors", []),
            )
            db.execute(
                update(jobs)
                .where(jobs.c.id == job.id)
                .values(
                    status=status,
                    stage=status,
                    attempts=state.get("attempt", 0),
                    error_code=(state.get("errors") or [None])[0] if finished else None,
                )
            )

    try:
        if job.status == "QUEUED_RESUME" and continuation is None:
            raise WorkflowError("invalid_resume_checkpoint")
        root = workspace()
        source = root / str(job.project_id)
        with engine.connect() as db:
            expected = db.execute(
                select(
                    imports.c.complete_hash, imports.c.commit_sha, imports.c.scope
                ).where(imports.c.project_id == job.project_id)
            ).one()
            records = {
                r.path: r._mapping
                for r in db.execute(
                    select(source_files).where(
                        source_files.c.project_id == job.project_id
                    )
                )
            }

        if job.status in {"QUEUED_VERIFY", "QUEUED_VERIFY_REPAIR"} and (
            not resume or not resume.get("candidate")
        ):
            raise WorkflowError("saved_candidate_missing")
        if (
            resume
            and start_at != "analysis"
            and (
                resume.get("original_hash") != expected.complete_hash
                or resume.get("job_id") != str(job.id)
                or resume.get("project_id") != str(job.project_id)
            )
        ):
            raise WorkflowError("resume_snapshot_mismatch")

        def load():
            return load_snapshot(source, expected.complete_hash)

        def cancelled():
            with engine.connect() as db:
                return (
                    db.execute(
                        select(jobs.c.status).where(jobs.c.id == job.id)
                    ).scalar_one()
                    == "CANCELLED"
                )

        class Provider:
            def __init__(self):
                self.client = None
                self.calls = list(previous_usage)

            def ask(self, *args):
                if time.monotonic() > deadline:
                    raise WorkflowError("job_deadline")
                if cancelled():
                    raise WorkflowError("job_interrupted")
                if self.client is None:
                    self.client = Gemini(job.provider_model)
                    self.client.deadline = deadline
                    self.client.cancelled = cancelled
                    self.client.charged = sum(
                        c.get("tokens")
                        if c.get("tokens") is not None
                        else c.get("reserved", self.client.context + 4352)
                        for c in self.calls
                    )
                    self.client.calls = self.calls
                return self.client.ask(*args)

        provider = Provider()
        if not resume:
            provider.client = Gemini(job.provider_model)
            provider.client.calls = provider.calls
            provider.client.deadline = deadline
            provider.client.cancelled = cancelled
        with engine.connect() as db:
            url = db.execute(
                select(projects.c.repository_url).where(projects.c.id == job.project_id)
            ).scalar_one()
        runner = (
            None
            if job.mode == "multilanguage"
            else configured_runner(
                job.project_id,
                job.active_owner,
                url,
                expected.complete_hash,
                cancelled,
                job_id=job.id,
                revision_id=resume.get("revision_id") if resume else None,
            )
        )
        home = root / "agent-runs" / str(job.id)
        if not resume:
            home.mkdir(mode=0o700, parents=True, exist_ok=False)
        elif home.resolve() != home or not home.is_dir():
            raise WorkflowError("resume_artifacts_missing")

        def checkpoint(state, calls):
            provenance = getattr(runner, "provenance", None)
            save(
                {
                    **state,
                    "project_id": str(job.project_id),
                    "job_id": str(job.id),
                    "original_sha": expected.commit_sha,
                    "original_hash": expected.complete_hash,
                    "baseline_runtime": None if job.mode == "multilanguage" else "3.10",
                    "target_runtime": None if job.mode == "multilanguage" else "3.12",
                    "mode": job.mode,
                    **(
                        {"runtime_provenance": provenance}
                        if isinstance(provenance, dict)
                        else {}
                    ),
                },
                calls,
            )

        with heartbeat(engine, agent_runs, job.id, agent_runs.c.heartbeat):
            workflow = Workflow(
                provider,
                load,
                records,
                home,
                checkpoint,
                runner,
                multilanguage=job.mode == "multilanguage",
                repository={
                    "url": url,
                    "commit": expected.commit_sha,
                    "scope": expected.scope or {},
                },
            )
            if job.status == "QUEUED_VERIFY_REPAIR":
                workflow.candidate_tree(resume)
            workflow.run(
                resume=resume,
                start_at=start_at,
                verification_only=job.status == "QUEUED_VERIFY",
            )
    except Exception as exc:
        code = (
            str(exc)
            if isinstance(exc, WorkflowError)
            else "workflow_infrastructure_failure"
        )
        with engine.connect() as db:
            active = db.execute(
                select(agent_runs.c.active_owner).where(agent_runs.c.job_id == job.id)
            ).scalar_one_or_none()
        if active and code != "job_interrupted":
            try:
                save(
                    {
                        **(history[-1] if history else {}),
                        "status": "FAILED",
                        "errors": [code],
                    },
                    provider.calls if provider else previous_usage,
                )
            except WorkflowError as race:
                if str(race) != "job_interrupted":
                    raise
    finally:
        if provider and provider.client:
            provider.client.client.close()
    return True
