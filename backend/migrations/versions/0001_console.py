"""Create the project console metadata tables."""
from alembic import op
import sqlalchemy as sa

revision = "0001_console"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("projects",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("owner_id", sa.String(), nullable=False),
                    sa.Column("repository_url", sa.String(), nullable=False))
    op.create_index("ix_projects_owner_id", "projects", ["owner_id"])
    op.create_table("jobs",
                    sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
                    sa.Column("status", sa.String(), nullable=False),
                    sa.Column("stage", sa.String(), nullable=False),
                    sa.Column("attempts", sa.Integer(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("error_code", sa.String()))
    op.create_index("ix_jobs_project_id", "jobs", ["project_id"])


def downgrade():
    op.drop_table("jobs")
    op.drop_table("projects")
