"""Claim durable import requests and analyze source without importing repository modules."""

import argparse
import hashlib
from itertools import batched
import json
from .ingestion import snapshot_digest
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, update, delete
from threading import Event, Thread
from sqlalchemy.exc import SQLAlchemyError

from .database import configured_engine, sqlite_worker_guard

from .api import (
    jobs,
    projects,
    imports,
    source_files,
    findings,
    repository_approvals,
    worker_presence,
)
from .persistence import insert_once
from .intelligence import analyze
from .events import log_event
from .leases import heartbeat
from .repository import AnalysisScope, ImportFailure, fetch_sources
from .scanners import Finding
from .static_tools import scan_source


def workspace():
    root = Path(os.environ.get("WORKSPACE_ROOT", ".refyn-workspaces")).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def claim(engine):
    now = datetime.now(timezone.utc)
    with engine.begin() as db:
        expired = select(imports.c.job_id).where(
            imports.c.active_owner.is_not(None),
            imports.c.claimed_at < now - timedelta(minutes=16),
        )
        if db.dialect.name == "postgresql":
            expired = expired.join(jobs, jobs.c.id == imports.c.job_id).with_for_update(
                skip_locked=True, of=jobs
            )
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
            update(imports)
            .where(imports.c.job_id.in_(expired))
            .values(active_owner=None)
        )
        pending = (
            select(
                imports.c.job_id,
                imports.c.project_id,
                projects.c.repository_url,
                projects.c.owner_id,
            )
            .join(projects, projects.c.id == imports.c.project_id)
            .join(jobs, jobs.c.id == imports.c.job_id)
            .where(jobs.c.status == "QUEUED")
            .order_by(jobs.c.created_at)
            .limit(1)
        )
        if db.dialect.name == "postgresql":
            pending = pending.with_for_update(skip_locked=True, of=jobs)
        job = db.execute(pending).first()
        if job is None:
            return None
        changed = db.execute(
            update(jobs)
            .where(jobs.c.id == job.job_id, jobs.c.status == "QUEUED")
            .values(status="IMPORTING", stage="IMPORTING")
        )
        if changed.rowcount != 1:
            return None
        db.execute(
            update(imports).where(imports.c.job_id == job.job_id).values(claimed_at=now)
        )
        log_event(db, job.job_id, "import_claimed", "IMPORTING")
        return job


def process_one(engine):
    job = claim(engine)
    if job is None:
        from .agent_service import process_agent

        return process_agent(engine)
    published = None
    try:
        root = workspace()
        with (
            heartbeat(engine, imports, job.job_id, imports.c.claimed_at),
            tempfile.TemporaryDirectory(dir=root) as tmp,
        ):
            stage = Path(tmp)
            complete = {}
            with engine.connect() as db:
                scope = db.execute(
                    select(imports.c.scope).where(imports.c.job_id == job.job_id)
                ).scalar_one()
            counts = {}
            options = {
                "scope": AnalysisScope.model_validate(scope or {}),
                "counts": counts,
            }
            with engine.connect() as db:
                approved = db.execute(
                    select(repository_approvals.c.owner_id).where(
                        repository_approvals.c.owner_id == job.owner_id,
                        repository_approvals.c.repository_url == job.repository_url,
                    )
                ).first()
            if approved:
                key = job.repository_url.removeprefix(
                    "https://github.com/"
                ).removesuffix(".git")
                sha, manifest, sources = fetch_sources(
                    job.repository_url, stage, complete, (key,), **options
                )
            else:
                sha, manifest, sources = fetch_sources(
                    job.repository_url, stage, complete, **options
                )
            complete_hash = snapshot_digest(complete)
            store = stage / "sources"
            store.mkdir(mode=0o700)
            with engine.begin() as db:
                db.execute(
                    update(jobs)
                    .where(jobs.c.id == job.job_id, jobs.c.status == "IMPORTING")
                    .values(status="ANALYZING", stage="ANALYZING")
                )
                if (
                    db.execute(
                        select(jobs.c.status).where(jobs.c.id == job.job_id)
                    ).scalar_one()
                    != "ANALYZING"
                ):
                    raise ImportFailure("job_cancelled")
                log_event(
                    db, job.job_id, "snapshot_imported", "ANALYZING", commit_sha=sha
                )
            inventory = {}
            for path, content in complete.items():
                blob = hashlib.sha256(content).hexdigest()
                inventory[path] = blob
                (store / blob).write_bytes(content)
            (store / "inventory.json").write_text(
                json.dumps(inventory), encoding="utf8"
            )
            records = []
            issues = []
            failed = False
            for batch in batched(sources.items(), 16):
                with engine.connect() as db:
                    if (
                        db.execute(
                            select(imports.c.active_owner).where(
                                imports.c.job_id == job.job_id
                            )
                        ).scalar_one()
                        is None
                    ):
                        raise ImportFailure("worker_interrupted")
                for path, data in batch:
                    result = analyze(path, data)
                    scan = scan_source(path, data, result.language)
                    content_hash = hashlib.sha256(data).hexdigest()
                    records.append(
                        dict(
                            project_id=job.project_id,
                            path=path,
                            language=result.language,
                            sha256=content_hash,
                            analysis=result.model_dump(),
                            scan=scan.model_dump() if scan else None,
                        )
                    )
                    if scan:
                        issues.extend(scan.findings)
                        failed |= result.language == "python" and any(
                            v != "completed" for v in scan.status.values()
                        )
                    issues.extend(
                        Finding(
                            tool="tree-sitter",
                            rule=d.kind,
                            path=path,
                            line=d.start_line,
                            severity="error",
                            message=d.name,
                        )
                        for d in result.diagnostics
                    )
            destination = root / str(job.project_id)
            with engine.begin() as db:
                db.execute(
                    select(jobs.c.id).where(jobs.c.id == job.job_id).with_for_update()
                )
                acquired = db.execute(
                    update(imports)
                    .where(
                        imports.c.job_id == job.job_id,
                        imports.c.active_owner.is_not(None),
                    )
                    .values(
                        active_owner=None,
                        commit_sha=sha,
                        source_hash=manifest,
                        complete_hash=complete_hash,
                        counts=counts,
                    )
                )
                if acquired.rowcount != 1:
                    raise ImportFailure("worker_interrupted")
                db.execute(source_files.insert(), records)
                if issues:
                    db.execute(
                        findings.insert(),
                        [
                            dict(
                                id=uuid4(),
                                job_id=job.job_id,
                                **f.model_dump(include=set(findings.c.keys())),
                            )
                            for f in issues
                        ],
                    )
                state = "FAILED" if failed else "ANALYZED"
                db.execute(
                    update(jobs)
                    .where(jobs.c.id == job.job_id)
                    .values(
                        status=state,
                        stage=state,
                        error_code="scanner_failed" if failed else None,
                    )
                )
                log_event(
                    db,
                    job.job_id,
                    "analysis_finished",
                    state,
                    files=len(records),
                    findings=len(issues),
                )
                store.rename(destination)
                published = destination
            published = None
    except Exception as exc:
        if published:
            shutil.rmtree(published)
        code = (
            str(exc) if isinstance(exc, ImportFailure) else "import_or_analysis_failed"
        )
        with engine.begin() as db:
            result = db.execute(
                update(jobs)
                .where(
                    jobs.c.id == job.job_id,
                    jobs.c.status.in_(["IMPORTING", "ANALYZING"]),
                )
                .values(status="FAILED", stage="FAILED", error_code=code)
            )
            if result.rowcount:
                log_event(db, job.job_id, "import_failed", "FAILED", code=code)
            db.execute(
                update(imports)
                .where(imports.c.job_id == job.job_id)
                .values(active_owner=None)
            )
    return True


def run_worker(engine):
    worker = uuid4()
    stop = Event()

    def mark_presence():
        now = datetime.now(timezone.utc)
        with engine.begin() as db:
            db.execute(
                delete(worker_presence).where(
                    worker_presence.c.seen_at < now - timedelta(hours=1)
                )
            )
            insert_once(db, worker_presence, id=worker, seen_at=now)
            db.execute(
                update(worker_presence)
                .where(worker_presence.c.id == worker)
                .values(seen_at=now)
            )

    def pulse():
        while not stop.wait(5):
            try:
                mark_presence()
            except SQLAlchemyError:
                continue

    mark_presence()
    thread = Thread(target=pulse, daemon=True)
    thread.start()
    try:
        while True:
            if not process_one(engine):
                time.sleep(1)
    finally:
        stop.set()
        thread.join(timeout=2)
        with engine.begin() as db:
            db.execute(delete(worker_presence).where(worker_presence.c.id == worker))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--purge-deleted", action="store_true")
    args = parser.parse_args()
    engine = configured_engine()
    with sqlite_worker_guard(engine):
        if args.purge_deleted:
            from .retention import purge

            purge(engine)
            raise SystemExit(0)
        if args.once:
            process_one(engine)
            raise SystemExit(0)
        run_worker(engine)
