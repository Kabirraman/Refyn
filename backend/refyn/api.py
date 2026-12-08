"""Read owner-scoped project metadata. Start with uvicorn backend.refyn.api:create_app --factory."""

import json
import os
from pathlib import Path

from .database import configured_engine
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import (
    Index,
    update,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Uuid,
    select,
    func,
)

from .review_schema import register_review
from .run_schema import register_runs
from .analysis_schema import register
from .analysis_api import install
from .auth import COOKIE, SESSION_SECONDS, OwnerAuthentication, issue_session
from .persistence import register_persistence
from .gemini import (
    DEFAULT_MODEL,
    MODEL_PATTERN,
    PROVIDER_MESSAGES,
    Gemini,
    WorkflowError,
)

metadata = MetaData()
projects = Table(
    "projects",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("repository_url", String, nullable=False),
    Column("deleted_at", DateTime(timezone=True), index=True),
    Column("purged_at", DateTime(timezone=True)),
)


jobs = Table(
    "jobs",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("project_id", Uuid, ForeignKey("projects.id"), nullable=False, index=True),
    Column("status", String, nullable=False),
    Column("stage", String, nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("error_code", String),
)


Index("ix_jobs_queue", jobs.c.status, jobs.c.created_at)
users, migration_tasks, revisions, test_bundles, verification_runs, audit_events = (
    register_persistence(metadata)
)
evidence_tables = (migration_tasks, revisions, test_bundles, verification_runs)
imports, source_files, findings = register(metadata)
agent_runs = register_runs(metadata)
workflow_events, approvals = register_review(metadata)
repository_approvals = Table(
    "repository_approvals",
    metadata,
    Column("owner_id", String(255), primary_key=True),
    Column("repository_url", String(256), primary_key=True),
    Column("approved_at", DateTime(timezone=True), nullable=False),
)
worker_presence = Table(
    "worker_presence",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("seen_at", DateTime(timezone=True), nullable=False),
)


class JobSummary(BaseModel):
    id: UUID
    status: str
    stage: str
    attempts: int
    created_at: datetime
    error_code: str | None
    modernization: bool = False


class Project(BaseModel):
    id: UUID
    repository_url: str


class ProviderSelection(BaseModel):
    model: str | None = Field(default=None, pattern=MODEL_PATTERN)


class ProviderProbe(BaseModel):
    ok: StrictBool


def create_app(engine=None, accounts=None):
    if engine is None:
        engine = configured_engine()
    if accounts is None:
        accounts = json.loads(os.environ["REFYN_TOKEN_OWNERS"])
    app = FastAPI(
        redirect_slashes=False,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )
    app.add_middleware(OwnerAuthentication, accounts=accounts)

    @app.middleware("http")
    async def identify_request(request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error(request, status, code, message):
        return JSONResponse(
            status_code=status,
            content=dict(
                code=code,
                message=message,
                request_id=request.state.request_id,
                details={},
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return error(request, 422, "invalid_input", "Invalid request parameters")

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        response = error(request, exc.status_code, "http_error", "Request unavailable")
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        return error(
            request, 503, "database_unavailable", "Project database unavailable"
        )

    @app.get("/api/v1/session")
    def current_session():
        return {"authenticated": True}

    @app.post("/api/v1/session")
    def login(request: Request):
        digest = request.state.bearer_digest
        if digest is None:
            return error(
                request, 401, "token_required", "Provide the operator access token"
            )
        secure = request.url.scheme == "https"
        if not secure and request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return error(
                request,
                403,
                "https_required",
                "Browser login requires HTTPS or loopback",
            )
        response = JSONResponse({"authenticated": True})
        response.set_cookie(
            COOKIE,
            issue_session(digest),
            max_age=SESSION_SECONDS,
            path="/api/v1",
            httponly=True,
            samesite="strict",
            secure=secure,
        )
        return response

    @app.delete("/api/v1/session")
    def logout():
        response = JSONResponse({"authenticated": False})
        response.delete_cookie(COOKIE, path="/api/v1", httponly=True, samesite="strict")
        return response

    @app.get("/api/v1/health/ready")
    def ready():
        with engine.connect() as connection:
            connection.execute(select(projects).limit(0))
            connection.execute(select(jobs).limit(0))
            for table in (
                imports,
                source_files,
                findings,
                agent_runs,
                workflow_events,
                approvals,
                users,
                *evidence_tables,
                audit_events,
                repository_approvals,
                worker_presence,
            ):
                connection.execute(select(table).limit(0))
        return {"status": "ready", "service": "project-api"}

    @app.get("/api/v1/health/live")
    def live():
        return {"status": "live"}

    @app.get("/api/v1/worker/status")
    def worker_status():
        with engine.connect() as db:
            active = (
                db.execute(
                    select(worker_presence.c.id)
                    .where(
                        worker_presence.c.seen_at
                        > datetime.now(timezone.utc) - timedelta(seconds=20)
                    )
                    .limit(1)
                ).first()
                is not None
            )
        return {"available": active}

    benchmark_artifact = (
        Path(__file__).resolve().parents[2] / "benchmarks" / "results" / "raw.json"
    )

    @app.get("/api/v1/benchmarks")
    def benchmark_summary(request: Request):
        from .benchmark_evidence import summarize

        try:
            return summarize(json.loads(benchmark_artifact.read_text(encoding="utf8")))
        except (OSError, ValueError, TypeError, KeyError):
            return error(
                request,
                503,
                "benchmark_unavailable",
                "Saved benchmark evidence unavailable",
            )

    @app.get("/api/v1/benchmarks/evidence")
    def benchmark_download(request: Request):
        from fastapi.responses import FileResponse

        if not benchmark_artifact.is_file():
            return error(
                request,
                503,
                "benchmark_unavailable",
                "Saved benchmark evidence unavailable",
            )
        return FileResponse(
            benchmark_artifact,
            media_type="application/json",
            filename="refyn-benchmark.json",
        )

    @app.get("/api/v1/benchmarks/static-languages")
    def static_language_benchmark(request: Request):
        artifact = benchmark_artifact.with_name("multilanguage-static.json")
        try:
            return json.loads(artifact.read_text(encoding="utf8"))
        except (OSError, ValueError):
            return error(
                request,
                503,
                "benchmark_unavailable",
                "Static language benchmark unavailable",
            )

    @app.get("/api/v1/workspace")
    def workspace_summary(request: Request):
        owner = request.state.owner
        scope = (projects.c.owner_id == owner, projects.c.deleted_at.is_(None))
        modern = (
            select(agent_runs.c.job_id).where(agent_runs.c.job_id == jobs.c.id).exists()
        )
        with engine.connect() as db:
            repositories = [
                dict(row, languages=[], file_count=0)
                for row in db.execute(
                    select(
                        projects.c.id,
                        projects.c.repository_url,
                        imports.c.commit_sha,
                        jobs.c.status.label("analysis_status"),
                    )
                    .select_from(
                        projects.outerjoin(
                            imports, imports.c.project_id == projects.c.id
                        ).outerjoin(jobs, imports.c.job_id == jobs.c.id)
                    )
                    .where(*scope)
                    .order_by(projects.c.repository_url)
                ).mappings()
            ]
            by_id = {row["id"]: row for row in repositories}
            for project_id, language, count in db.execute(
                select(source_files.c.project_id, source_files.c.language, func.count())
                .select_from(source_files.join(projects))
                .where(*scope)
                .group_by(source_files.c.project_id, source_files.c.language)
                .order_by(source_files.c.language)
            ):
                by_id[project_id]["languages"].append(language)
                by_id[project_id]["file_count"] += count
            for project_id, stamp in db.execute(
                select(jobs.c.project_id, func.max(jobs.c.created_at))
                .join(projects)
                .where(*scope)
                .group_by(jobs.c.project_id)
            ):
                if project_id in by_id:
                    by_id[project_id]["updated_at"] = stamp
            statuses = dict(
                db.execute(
                    select(jobs.c.status, func.count())
                    .join(projects)
                    .where(*scope, modern)
                    .group_by(jobs.c.status)
                ).all()
            )
            activity = (
                db.execute(
                    select(
                        jobs, projects.c.repository_url, modern.label("modernization")
                    )
                    .join(projects)
                    .where(*scope, modern)
                    .order_by(jobs.c.created_at.desc(), jobs.c.id)
                    .limit(100)
                )
                .mappings()
                .all()
            )
        return {
            "repositories": repositories,
            "activity": activity,
            "counts": {
                "repositories": len(repositories),
                "runs": sum(statuses.values()),
                "verified": sum(
                    statuses.get(status, 0)
                    for status in ("SANDBOX_VERIFIED", "APPROVED", "EXPORTED")
                ),
                "review": statuses.get("SANDBOX_VERIFIED", 0),
            },
        }

    @app.post("/api/v1/workspace/gemini/test")
    def test_gemini(body: ProviderSelection, request: Request):
        client = None
        try:
            client = Gemini(body.model)
            client.max_attempts = 1
            client.fallback = None
            result = client.ask(
                "connectivity", 'Return {"ok": true}.', {}, ProviderProbe
            )
            if not result.ok:
                raise WorkflowError("invalid_provider_payload")
            return {"ok": True, "model": client.model}
        except WorkflowError as exc:
            code = str(exc)
            return error(
                request,
                503,
                code,
                PROVIDER_MESSAGES.get(
                    code, "Gemini probe failed. Check configuration and retry."
                ),
            )
        finally:
            if client:
                client.client.close()

    @app.get("/api/v1/workspace/settings")
    def workspace_settings(request: Request):
        from .repository import allowlist, repository_limits
        from .scanner_inventory import scanner_inventory

        with engine.connect() as db:
            approved = (
                db.execute(
                    select(repository_approvals.c.repository_url)
                    .where(repository_approvals.c.owner_id == request.state.owner)
                    .order_by(repository_approvals.c.repository_url)
                )
                .scalars()
                .all()
            )
        return {
            "operator": request.state.owner,
            "provider_configured": bool(os.getenv("GEMINI_API_KEY")),
            "provider_model": os.getenv("GEMINI_MODEL") or DEFAULT_MODEL,
            "default_provider_model": DEFAULT_MODEL,
            "fallback_provider_model": os.getenv("GEMINI_FALLBACK_MODEL")
            if os.getenv("GEMINI_FALLBACK_TESTED") == "1"
            else None,
            "execution_backend": os.getenv("REFYN_EXECUTION_BACKEND", "pending"),
            "repository_approvals": approved,
            "configured_allowlist": sorted(allowlist()),
            "limits": repository_limits(),
            "scanner_inventory": scanner_inventory(),
        }

    def owned(request):
        return select(projects.c.id, projects.c.repository_url).where(
            projects.c.owner_id == request.state.owner, projects.c.deleted_at.is_(None)
        )

    @app.get("/api/v1/projects", response_model=list[Project])
    def list_projects(request: Request):
        with engine.connect() as connection:
            return (
                connection.execute(owned(request).order_by(projects.c.id))
                .mappings()
                .all()
            )

    @app.get("/api/v1/projects/{project_id}", response_model=Project)
    def get_project(project_id: UUID, request: Request):
        with engine.connect() as connection:
            project = (
                connection.execute(owned(request).where(projects.c.id == project_id))
                .mappings()
                .one_or_none()
            )
        if project is None:
            return error(request, 404, "project_not_found", "Project unavailable")
        return project

    @app.delete("/api/v1/projects/{project_id}", status_code=204)
    def delete_project(project_id: UUID, request: Request):
        with engine.begin() as db:
            # Use the same project row lock as modernization submission.
            locked = db.execute(
                update(projects)
                .where(
                    projects.c.id == project_id,
                    projects.c.owner_id == request.state.owner,
                    projects.c.deleted_at.is_(None),
                )
                .values(deleted_at=None)
            )
            if locked.rowcount != 1:
                return error(request, 404, "project_not_found", "Project unavailable")
            for table in (imports, agent_runs):
                active = db.execute(
                    select(table.c.job_id)
                    .join(jobs, jobs.c.id == table.c.job_id)
                    .where(
                        jobs.c.project_id == project_id,
                        table.c.active_owner.is_not(None),
                    )
                ).first()
                if active:
                    return error(
                        request,
                        409,
                        "active_job",
                        "Cancel or finish active jobs before deleting",
                    )
            stamp = datetime.now(timezone.utc)
            db.execute(
                update(projects)
                .where(projects.c.id == project_id)
                .values(deleted_at=stamp)
            )
            db.execute(
                audit_events.insert().values(
                    project_id=project_id,
                    actor=request.state.owner,
                    action="project_deleted",
                    at=stamp,
                )
            )

    @app.get("/api/v1/projects/{project_id}/jobs", response_model=list[JobSummary])
    def project_jobs(project_id: UUID, request: Request):
        owner_project = owned(request).where(projects.c.id == project_id)
        with engine.connect() as connection:
            if connection.execute(owner_project).first() is None:
                return error(request, 404, "project_not_found", "Project unavailable")
            statement = (
                select(
                    jobs,
                    select(agent_runs.c.job_id)
                    .where(agent_runs.c.job_id == jobs.c.id)
                    .exists()
                    .label("modernization"),
                )
                .join(projects)
                .where(
                    projects.c.owner_id == request.state.owner,
                    projects.c.id == project_id,
                )
                .order_by(jobs.c.created_at.desc(), jobs.c.id)
                .limit(50)
            )
            return connection.execute(statement).mappings().all()

    install(app, engine, error)
    from .agent_service import install as install_agents

    install_agents(app, engine, error)
    from .review import install as install_review

    install_review(app, engine, error)
    return app
