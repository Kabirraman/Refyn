import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text

from backend.refyn.api import (
    agent_runs,
    audit_events,
    evidence_tables,
    jobs,
    metadata,
    projects,
    users,
)
from backend.refyn.database import sqlite_worker_guard
from backend.refyn.retention import purge


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.url = "sqlite:///" + (self.root / "persistence.db").as_posix()
        self.engine = create_engine(self.url)
        self.addCleanup(self.engine.dispose)

    def test_populated_migration_round_trip(self):
        cfg = Config("alembic.ini")
        stamp = datetime.now(timezone.utc)
        project, job = uuid4(), uuid4()
        with patch.dict(os.environ, {"DATABASE_URL": self.url}):
            command.upgrade(cfg, "0004_human_review")
            with self.engine.begin() as db:
                db.execute(
                    text(
                        "insert into projects (id, owner_id, repository_url) "
                        "values (:id, 'owner', 'https://github.com/a/b')"
                    ),
                    {"id": project.hex},
                )
                db.execute(
                    jobs.insert().values(
                        id=job,
                        project_id=project,
                        status="FAILED",
                        stage="FAILED",
                        attempts=1,
                        created_at=stamp,
                    )
                )
                db.execute(
                    agent_runs.insert().values(
                        job_id=job,
                        consent_at=stamp,
                        usage=[],
                        checkpoints=[
                            {
                                "event": "coordinator",
                                "status": "FAILED",
                                "revision_id": "r",
                                "test_hash": "h",
                                "plan": [{"id": "task"}],
                            }
                        ],
                    )
                )
            command.upgrade(cfg, "head")
            command.downgrade(cfg, "0004_human_review")
            command.upgrade(cfg, "head")
        with self.engine.connect() as db:
            for table in (users, *evidence_tables):
                self.assertEqual(len(db.execute(select(table)).all()), 1, table.name)

    def test_cli_guard_releases_and_denies_second_worker(self):
        with sqlite_worker_guard(self.engine):
            with self.assertRaises(RuntimeError), sqlite_worker_guard(self.engine):
                self.fail("second worker acquired lock")
        with sqlite_worker_guard(self.engine):
            pass

    def test_retention_purges_only_expired_deleted_workspaces(self):
        metadata.create_all(self.engine)
        expired, recent, job = uuid4(), uuid4(), uuid4()
        today = datetime.now(timezone.utc)
        with self.engine.begin() as db:
            for project, age in [(expired, 31), (recent, 1)]:
                db.execute(
                    projects.insert().values(
                        id=project,
                        owner_id="owner",
                        repository_url="https://github.com/a/b",
                        deleted_at=today - timedelta(days=age),
                    )
                )
            db.execute(
                jobs.insert().values(
                    id=job,
                    project_id=expired,
                    status="FAILED",
                    stage="FAILED",
                    attempts=1,
                    created_at=today,
                )
            )
        artifacts = [
            self.root / str(expired),
            self.root / str(recent),
            self.root / "agent-runs" / str(job),
        ]
        for path in artifacts:
            path.mkdir(parents=True)
        with patch.dict(
            os.environ,
            {"WORKSPACE_ROOT": str(self.root), "REFYN_DELETED_WORKSPACE_DAYS": "30"},
        ):
            purge(self.engine)
            purge(self.engine)
        self.assertEqual([path.exists() for path in artifacts], [False, True, False])
        with self.engine.connect() as db:
            self.assertEqual(
                db.execute(select(audit_events.c.action)).scalar_one(),
                "workspace_purged",
            )
            self.assertEqual(len(db.execute(select(jobs)).all()), 1)
