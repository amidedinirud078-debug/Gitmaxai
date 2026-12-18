"""Add Super Admin GitHub connection and global repository catalog."""
from alembic import op
import sqlalchemy as sa

revision = "0002_github_integration"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "github_connections",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("connected_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("github_user_id", sa.BigInteger(), nullable=False),
        sa.Column("github_login", sa.String(length=100), nullable=False),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("scopes", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_github_connections_connected_by", "github_connections", ["connected_by"])
    op.create_table(
        "github_oauth_states",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("state_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("initiated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_github_oauth_states_state_hash", "github_oauth_states", ["state_hash"], unique=True)
    op.create_index("ix_github_oauth_states_expires_at", "github_oauth_states", ["expires_at"])
    op.create_table(
        "global_repositories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("html_url", sa.String(length=500), nullable=False),
        sa.Column("default_branch", sa.String(length=200), nullable=False),
        sa.Column("visibility", sa.String(length=20), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("added_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("full_name", name="uq_global_repositories_full_name"),
        sa.CheckConstraint("visibility IN ('public', 'private')", name="ck_global_repositories_visibility"),
    )
    op.create_index("ix_global_repositories_added_by", "global_repositories", ["added_by"])


def downgrade() -> None:
    op.drop_index("ix_global_repositories_added_by", table_name="global_repositories")
    op.drop_table("global_repositories")
    op.drop_index("ix_github_oauth_states_expires_at", table_name="github_oauth_states")
    op.drop_index("ix_github_oauth_states_state_hash", table_name="github_oauth_states")
    op.drop_table("github_oauth_states")
    op.drop_index("ix_github_connections_connected_by", table_name="github_connections")
    op.drop_table("github_connections")
