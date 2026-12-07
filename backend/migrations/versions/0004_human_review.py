"""Store workflow events and revision-specific review decisions."""

from alembic import op
from sqlalchemy import MetaData, Table, Column, Uuid
from backend.refyn.review_schema import register_review

revision = "0004_human_review"
down_revision = "0003_agent_runs"
branch_labels = None
depends_on = None


def upgrade():
    metadata = MetaData()
    Table("jobs", metadata, Column("id", Uuid, primary_key=True))
    for table in register_review(metadata):
        table.create(op.get_bind())


def downgrade():
    op.drop_table("approvals")
    op.drop_table("workflow_events")
