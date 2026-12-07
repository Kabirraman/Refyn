"""Bind full inventories to import provenance and persist consented agent workflows."""

from alembic import op
import sqlalchemy as sa

revision = "0003_agent_runs"
down_revision = "0002_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("repository_imports", sa.Column("complete_hash", sa.String()))
    op.create_table(
        "agent_runs",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), primary_key=True),
        sa.Column("active_owner", sa.String(), unique=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("heartbeat", sa.DateTime(timezone=True)),
        sa.Column("checkpoints", sa.JSON(), nullable=False),
        sa.Column("usage", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("agent_runs")
    op.drop_column("repository_imports", "complete_hash")
