"""Introduce persisted repository analysis."""

from alembic import op
from sqlalchemy import MetaData, Table, Column, Uuid
from backend.refyn.analysis_schema import register

revision = "0002_analysis"
down_revision = "0001_console"
branch_labels = None
depends_on = None


def upgrade():
    metadata = MetaData()
    for name in ("projects", "jobs"):
        Table(name, metadata, Column("id", Uuid, primary_key=True))
    for table in register(metadata):
        if table.name == "repository_imports":
            from sqlalchemy import String, ForeignKey, DateTime

            op.create_table(
                table.name,
                Column("job_id", Uuid, ForeignKey("jobs.id"), primary_key=True),
                Column(
                    "project_id",
                    Uuid,
                    ForeignKey("projects.id"),
                    nullable=False,
                    unique=True,
                ),
                Column("active_owner", String, unique=True),
                Column("claimed_at", DateTime(timezone=True)),
                Column("commit_sha", String),
                Column("source_hash", String),
            )
        else:
            table.create(op.get_bind())


def downgrade():
    for name in ("findings", "source_files", "repository_imports"):
        op.drop_table(name)
