"""Keep launcher presence and import consent private on hosted PostgreSQL."""
from alembic import op

revision = "0007_protect_local_metadata"
down_revision = "0006_developer_experience"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        # Refyn connects as the database role that owns its tables. Other roles
        # receive no row-level access through a hosted database's data API.
        op.execute("ALTER TABLE repository_approvals ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE worker_presence ENABLE ROW LEVEL SECURITY")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE worker_presence DISABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE repository_approvals DISABLE ROW LEVEL SECURITY")
