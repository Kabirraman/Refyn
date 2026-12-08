"""Persist the selected modernization mode, preserving existing Python runs."""

from alembic import op
from sqlalchemy import Column, String

revision = "0010_modernization_mode"
down_revision = "0009_analysis_scope"


def upgrade():
    op.add_column(
        "agent_runs",
        Column("mode", String(32), server_default="modernization", nullable=False),
    )


def downgrade():
    with op.batch_alter_table("agent_runs") as table:
        table.drop_column("mode")
