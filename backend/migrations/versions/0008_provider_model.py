"""Persist the selected provider model for each modernization run."""

from alembic import op
from sqlalchemy import Column, String

revision = "0008_provider_model"
down_revision = "0007_protect_local_metadata"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("agent_runs", Column("provider_model", String(80)))


def downgrade():
    op.drop_column("agent_runs", "provider_model")
