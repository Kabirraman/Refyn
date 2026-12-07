"""Normalize existing checkpoints and add durable project lifecycle records."""

from alembic import op
from sqlalchemy import Column, DateTime, select

from backend.refyn.api import agent_runs, projects, users, evidence_tables, audit_events
from backend.refyn.persistence import insert_once, persist_evidence

revision = "0005_persistence"
down_revision = "0004_human_review"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", Column("deleted_at", DateTime(timezone=True)))
    op.add_column("projects", Column("purged_at", DateTime(timezone=True)))
    op.create_index("ix_projects_deleted_at", "projects", ["deleted_at"])
    op.create_index("ix_jobs_queue", "jobs", ["status", "created_at"])
    db = op.get_bind()
    for table in (users, *evidence_tables, audit_events):
        table.create(db)
    for owner in db.execute(select(projects.c.owner_id).distinct()).scalars():
        insert_once(db, users, id=owner)
    for job_id, history in db.execute(
        select(agent_runs.c.job_id, agent_runs.c.checkpoints)
    ):
        for sequence, state in enumerate(history, 1):
            persist_evidence(db, evidence_tables, job_id, state, sequence)


def downgrade():
    for name in (
        "audit_events",
        "verification_runs",
        "test_bundles",
        "revisions",
        "migration_tasks",
        "users",
    ):
        op.drop_table(name)
    op.drop_index("ix_jobs_queue", table_name="jobs")
    op.drop_index("ix_projects_deleted_at", table_name="projects")
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("purged_at")
        batch.drop_column("deleted_at")
