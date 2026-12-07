"""Persist repository analysis consent and report worker heartbeat availability."""
from alembic import op
from backend.refyn.api import repository_approvals, worker_presence

revision = "0006_developer_experience"
down_revision = "0005_persistence"
branch_labels = None
depends_on = None


def upgrade():
    for table in (repository_approvals, worker_presence):
        table.create(op.get_bind())


def downgrade():
    op.drop_table("worker_presence")
    op.drop_table("repository_approvals")
