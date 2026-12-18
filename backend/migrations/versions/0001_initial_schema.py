"""Initial OPBRAIN relational schema and PostgreSQL tenant RLS.

This baseline also adopts databases created by the earlier create_all() prototype:
existing tables and indexes are preserved rather than recreated.
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _ensure_index(name: str, table: str, columns: list[str], unique: bool = False) -> None:
    existing = {item["name"] for item in _inspector().get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    tables = set(_inspector().get_table_names())

    if "users" not in tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("role", sa.String(length=20), server_default="user", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("role IN ('user', 'super_admin')", name="ck_users_role"),
        )
    _ensure_index("ix_users_email", "users", ["email"], unique=True)

    if "auth_sessions" not in tables:
        op.create_table(
            "auth_sessions",
            sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    _ensure_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    _ensure_index("ix_auth_sessions_refresh_token_hash", "auth_sessions", ["refresh_token_hash"], unique=True)
    _ensure_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])
    _ensure_index("ix_auth_sessions_refresh_expires_at", "auth_sessions", ["refresh_expires_at"])
    _ensure_index("ix_auth_sessions_user_created", "auth_sessions", ["user_id", "created_at"])

    if "projects" not in tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    _ensure_index("ix_projects_owner_id", "projects", ["owner_id"])
    _ensure_index("ix_projects_owner_created", "projects", ["owner_id", "created_at"])

    if "repository_submissions" not in tables:
        op.create_table(
            "repository_submissions",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("url", sa.String(length=500), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    _ensure_index("ix_repository_submissions_owner_id", "repository_submissions", ["owner_id"])
    _ensure_index("ix_repository_submissions_owner_created", "repository_submissions", ["owner_id", "created_at"])

    if op.get_bind().dialect.name == "postgresql":
        for table in ("projects", "repository_submissions"):
            op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
            op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
            op.execute(sa.text(
                f"CREATE POLICY tenant_isolation ON {table} "
                "USING (owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer) "
                "WITH CHECK (owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer)"
            ))


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in ("projects", "repository_submissions"):
            op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
            op.execute(sa.text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
            op.execute(sa.text(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY"))
    op.drop_index("ix_repository_submissions_owner_created", table_name="repository_submissions")
    op.drop_index("ix_repository_submissions_owner_id", table_name="repository_submissions")
    op.drop_table("repository_submissions")
    op.drop_index("ix_projects_owner_created", table_name="projects")
    op.drop_index("ix_projects_owner_id", table_name="projects")
    op.drop_table("projects")
    op.drop_index("ix_auth_sessions_user_created", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_refresh_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_refresh_token_hash", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
