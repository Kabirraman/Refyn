"""Owner-scoped imports, snapshots, structural indexes and scanner evidence."""

import hashlib
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .ingestion import approved_url, github_url, relative_path
from .repository import AnalysisScope, allowlist, repository_limits


class ImportRequest(BaseModel):
    repository_url: str = Field(max_length=2048)
    approve_for_analysis: StrictBool = False
    scope: AnalysisScope = Field(default_factory=AnalysisScope)


class Queued(BaseModel):
    project_id: UUID
    job_id: UUID


def install(app, engine, error):
    from .api import (
        projects,
        jobs,
        imports,
        source_files,
        findings,
        agent_runs,
        users,
        repository_approvals,
    )
    from .persistence import insert_once, lock_owner
    from .events import log_event
    from .worker import workspace

    @app.post("/api/v1/imports/preflight")
    def preflight(body: ImportRequest, request: Request):
        try:
            url = github_url(body.repository_url)
        except ValueError:
            return error(
                request,
                422,
                "invalid_repository_url",
                "Use a public GitHub HTTPS repository",
            )
        return {
            "repository_url": url,
            "scope": body.scope,
            "limits": repository_limits(),
        }

    @app.post("/api/v1/projects", response_model=Queued, status_code=202)
    def queue(body: ImportRequest, request: Request):
        try:
            url = github_url(body.repository_url)
        except ValueError:
            return error(
                request,
                422,
                "repository_not_approved",
                "Use an operator-approved GitHub repository",
            )
        owner = request.state.owner
        project_id, job_id = uuid4(), uuid4()
        try:
            with engine.begin() as db:
                lock_owner(db, users, owner)
                prior = db.execute(
                    select(repository_approvals.c.owner_id).where(
                        repository_approvals.c.owner_id == owner,
                        repository_approvals.c.repository_url == url,
                    )
                ).first()
                if not prior and not body.approve_for_analysis:
                    try:
                        approved_url(url, allowlist())
                    except ValueError:
                        return error(
                            request,
                            422,
                            "repository_not_approved",
                            "Approve this public repository for analysis before importing",
                        )
                if body.approve_for_analysis:
                    insert_once(
                        db,
                        repository_approvals,
                        owner_id=owner,
                        repository_url=url,
                        approved_at=datetime.now(timezone.utc),
                    )
                if db.execute(
                    select(agent_runs.c.job_id).where(
                        agent_runs.c.active_owner == owner
                    )
                ).first():
                    return error(
                        request, 429, "active_job", "An owner job is already active"
                    )
                db.execute(
                    projects.insert().values(
                        id=project_id, owner_id=owner, repository_url=url
                    )
                )
                db.execute(
                    jobs.insert().values(
                        id=job_id,
                        project_id=project_id,
                        status="QUEUED",
                        stage="QUEUED",
                        attempts=0,
                        created_at=datetime.now(timezone.utc),
                    )
                )
                db.execute(
                    imports.insert().values(
                        job_id=job_id,
                        project_id=project_id,
                        active_owner=owner,
                        scope=body.scope.model_dump(),
                    )
                )
                log_event(db, job_id, "import_requested", "QUEUED")
        except IntegrityError:
            return error(
                request,
                429,
                "active_import",
                "An import is already active for this owner",
            )
        return Queued(project_id=project_id, job_id=job_id)

    @app.post("/api/v1/imports/{job_id}/retry", response_model=Queued, status_code=202)
    def retry_import(
        job_id: UUID, request: Request, scope: AnalysisScope | None = None
    ):
        with engine.connect() as db:
            row = db.execute(
                select(projects.c.repository_url, imports.c.scope)
                .select_from(
                    imports.join(projects).join(jobs, imports.c.job_id == jobs.c.id)
                )
                .where(
                    imports.c.job_id == job_id,
                    projects.c.owner_id == request.state.owner,
                    projects.c.deleted_at.is_(None),
                    jobs.c.status == "FAILED",
                )
            ).first()
        if row is None:
            return unavailable(request)
        return queue(
            ImportRequest(
                repository_url=row.repository_url,
                scope=scope or AnalysisScope.model_validate(row.scope or {}),
            ),
            request,
        )

    def project_owned(db, project_id, request):
        return db.execute(
            select(projects.c.id).where(
                projects.c.id == project_id,
                projects.c.deleted_at.is_(None),
                projects.c.owner_id == request.state.owner,
            )
        ).scalar_one_or_none()

    def unavailable(request):
        return error(request, 404, "not_found", "Resource unavailable")

    def scoped_files(project_id, request, *columns):
        return (
            select(*columns)
            .select_from(source_files.join(projects))
            .where(
                projects.c.deleted_at.is_(None),
                projects.c.owner_id == request.state.owner,
                source_files.c.project_id == project_id,
            )
        )

    @app.get("/api/v1/projects/{project_id}/files")
    def files(project_id: UUID, request: Request, path: str | None = None):
        with engine.connect() as db:
            if not project_owned(db, project_id, request):
                return unavailable(request)
            statement = scoped_files(
                project_id,
                request,
                source_files.c.path,
                source_files.c.language,
                source_files.c.sha256,
            )
            if path is None:
                return (
                    db.execute(statement.order_by(source_files.c.path)).mappings().all()
                )
            try:
                relative_path(path)
            except ValueError:
                return error(request, 422, "invalid_path", "Invalid source path")
            row = (
                db.execute(statement.where(source_files.c.path == path))
                .mappings()
                .one_or_none()
            )
            if row is None:
                return unavailable(request)
        directory = workspace() / str(project_id)
        blob = directory / row["sha256"]
        if (
            blob.resolve().parent != directory
            or directory.is_symlink()
            or not blob.is_file()
        ):
            return error(
                request, 409, "artifact_unavailable", "Source snapshot unavailable"
            )
        data = blob.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            return error(
                request,
                409,
                "integrity_failure",
                "Source snapshot failed integrity check",
            )
        return {**row, "source": data.decode("utf8")}

    @app.get("/api/v1/projects/{project_id}/analysis")
    def analysis(project_id: UUID, request: Request, path: str | None = None):
        with engine.connect() as db:
            if not project_owned(db, project_id, request):
                return unavailable(request)
            snapshot = (
                db.execute(
                    select(
                        imports.c.commit_sha,
                        imports.c.source_hash,
                        imports.c.job_id,
                        imports.c.scope,
                        imports.c.counts,
                    ).where(imports.c.project_id == project_id)
                )
                .mappings()
                .one_or_none()
            )
            statement = scoped_files(
                project_id,
                request,
                source_files.c.path,
                source_files.c.analysis,
                source_files.c.scan,
            )
            if path is not None:
                statement = statement.where(source_files.c.path == path)
            records = (
                db.execute(statement.order_by(source_files.c.path)).mappings().all()
            )
            if path and not records:
                return unavailable(request)
            return {"snapshot": snapshot, "files": records}

    @app.get("/api/v1/projects/{project_id}/analysis-report")
    def analysis_report(project_id: UUID, request: Request):
        payload = analysis(project_id, request)
        if isinstance(payload, JSONResponse):
            return payload
        if not payload["snapshot"] or not payload["snapshot"]["source_hash"]:
            return error(
                request, 409, "analysis_pending", "Analysis snapshot is unavailable"
            )
        return JSONResponse(
            jsonable_encoder(
                {"report_type": "static_analysis", "project_id": project_id, **payload}
            ),
            headers={
                "Content-Disposition": f'attachment; filename="refyn-analysis-{project_id}.json"'
            },
        )

    def index(project_id, request, kind, language, offset, limit):
        with engine.connect() as db:
            if not project_owned(db, project_id, request):
                return unavailable(request)
            statement = scoped_files(project_id, request, source_files.c.analysis)
            if language:
                statement = statement.where(source_files.c.language == language)
            entries = [
                entry
                for result in db.execute(
                    statement.order_by(source_files.c.path)
                ).scalars()
                for entry in result[kind]
            ]
            return {"total": len(entries), "items": entries[offset : offset + limit]}

    @app.get("/api/v1/projects/{project_id}/symbols")
    def symbols(
        project_id: UUID,
        request: Request,
        language: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=500),
    ):
        return index(project_id, request, "symbols", language, offset, limit)

    @app.get("/api/v1/projects/{project_id}/dependencies")
    def dependencies(
        project_id: UUID,
        request: Request,
        language: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=500),
    ):
        return index(project_id, request, "dependencies", language, offset, limit)

    def job_query(request, job_id):
        return (
            select(jobs)
            .join(projects)
            .where(
                jobs.c.id == job_id,
                projects.c.deleted_at.is_(None),
                projects.c.owner_id == request.state.owner,
            )
        )

    @app.get("/api/v1/jobs/{job_id}")
    def status(job_id: UUID, request: Request):
        with engine.connect() as db:
            row = db.execute(job_query(request, job_id)).mappings().one_or_none()
            return row if row else unavailable(request)

    @app.get("/api/v1/jobs/{job_id}/findings")
    def job_findings(job_id: UUID, request: Request):
        with engine.connect() as db:
            if db.execute(job_query(request, job_id)).first() is None:
                return unavailable(request)
            issues = (
                db.execute(
                    select(findings)
                    .where(findings.c.job_id == job_id)
                    .order_by(findings.c.path, findings.c.line)
                )
                .mappings()
                .all()
            )
            scans = db.execute(
                select(source_files.c.path, source_files.c.scan)
                .join(imports, imports.c.project_id == source_files.c.project_id)
                .where(imports.c.job_id == job_id)
            ).all()
            return {
                "items": issues,
                "scanner_status": {
                    path: scan["status"] for path, scan in scans if scan
                },
            }
