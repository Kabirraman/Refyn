"""Purge expired deleted-project artifacts while retaining database audit history."""

import os
import shutil
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from .api import audit_events, jobs, projects
from .worker import workspace


def purge(engine):
    days = int(os.environ.get("REFYN_DELETED_WORKSPACE_DAYS", "30"))
    if days < 1:
        raise ValueError("REFYN_DELETED_WORKSPACE_DAYS must be at least one")
    stamp = datetime.now(timezone.utc)
    root = workspace()
    expired = select(projects.c.id).where(
        projects.c.deleted_at < stamp - timedelta(days=days),
        projects.c.purged_at.is_(None),
    )
    if engine.dialect.name == "postgresql":
        expired = expired.with_for_update(skip_locked=True)
    with engine.begin() as db:
        for project in db.execute(expired).scalars().all():
            identifiers = db.execute(
                select(jobs.c.id).where(jobs.c.project_id == project)
            ).scalars()
            paths = [
                root / str(project),
                *(root / "agent-runs" / str(job) for job in identifiers),
            ]
            for path in paths:
                if path.resolve() != path:
                    raise ValueError("Linked workspace requires operator inspection")
                if path.exists():
                    shutil.rmtree(path)
            db.execute(
                update(projects).where(projects.c.id == project).values(purged_at=stamp)
            )
            db.execute(
                audit_events.insert().values(
                    project_id=project,
                    actor="retention-worker",
                    action="workspace_purged",
                    at=stamp,
                )
            )
