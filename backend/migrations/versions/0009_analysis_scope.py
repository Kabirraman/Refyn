"""Store analysis scopes and exact repository inventory counts."""

from alembic import op
from sqlalchemy import JSON, Column

revision = "0009_analysis_scope"
down_revision = "0008_provider_model"


def upgrade():
    op.add_column("repository_imports", Column("scope", JSON))
    op.add_column("repository_imports", Column("counts", JSON))


def downgrade():
    with op.batch_alter_table("repository_imports") as table:
        table.drop_column("counts")
        table.drop_column("scope")
