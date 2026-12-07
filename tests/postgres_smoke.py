"""Check concurrent PostgreSQL claims on a disposable migrated database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete

from backend.refyn.api import imports, jobs, projects, workflow_events
from backend.refyn.database import configured_engine
from backend.refyn.worker import claim


def main():
    engine = configured_engine()
    if engine.dialect.name != "postgresql":
        engine.dispose()
        raise ValueError("Use a disposable PostgreSQL database")
    cases = [(uuid4(), uuid4()) for _ in range(2)]
    try:
        with engine.begin() as db:
            for project, job in cases:
                db.execute(
                    projects.insert().values(
                        id=project,
                        owner_id=str(project),
                        repository_url="https://github.com/pypa/sampleproject",
                    )
                )
                db.execute(
                    jobs.insert().values(
                        id=job,
                        project_id=project,
                        status="QUEUED",
                        stage="QUEUED",
                        attempts=0,
                        created_at=datetime.now(timezone.utc),
                    )
                )
                db.execute(
                    imports.insert().values(
                        job_id=job, project_id=project, active_owner=str(project)
                    )
                )
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = list(pool.map(lambda _: claim(engine), cases))
        if {row.job_id for row in claimed if row} != {job for _, job in cases}:
            raise AssertionError(
                "concurrent PostgreSQL claims did not return two distinct jobs"
            )
    finally:
        with engine.begin() as db:
            job_ids = [job for _, job in cases]
            for table, column in (
                (workflow_events, workflow_events.c.job_id),
                (imports, imports.c.job_id),
                (jobs, jobs.c.id),
            ):
                db.execute(delete(table).where(column.in_(job_ids)))
            db.execute(
                delete(projects).where(
                    projects.c.id.in_([project for project, _ in cases])
                )
            )
        engine.dispose()


if __name__ == "__main__":
    main()
