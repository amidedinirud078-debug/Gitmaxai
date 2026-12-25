"""Add platform core tables: chat, per-user GitHub App, coding agent, admin, usage.

Additive and backward compatible. Owner-scoped tables get PostgreSQL RLS.
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_platform_core"
down_revision = "0004_knowledge"
branch_labels = None
depends_on = None

IS_PG = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in set(_inspector().get_table_names())


def _add_user_columns() -> None:
    existing = {c["name"] for c in _inspector().get_columns("users")}
    if "display_name" not in existing:
        op.add_column("users", sa.Column("display_name", sa.String(120), nullable=False, server_default=""))
    if "status" not in existing:
        op.add_column("users", sa.Column("status", sa.String(20), nullable=False, server_default="active"))
    if "updated_at" not in existing:
        op.add_column("users", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
        op.execute(sa.text("UPDATE users SET updated_at = created_at WHERE updated_at IS NULL"))
    if op.get_bind().dialect.name == "postgresql":
        checks = {c.get("name") for c in _inspector().get_check_constraints("users")}
        if "ck_users_status" not in checks:
            op.create_check_constraint("ck_users_status", "users", "status IN ('active', 'suspended')")


def _enable_rls(table: str, owner_column: str) -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
    op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
    op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
    op.execute(sa.text(
        f"CREATE POLICY tenant_isolation ON {table} "
        f"USING ({owner_column} = NULLIF(current_setting('app.current_user_id', true), '')::integer) "
        f"WITH CHECK ({owner_column} = NULLIF(current_setting('app.current_user_id', true), '')::integer)"
    ))


def upgrade() -> None:
    _add_user_columns()

    if not _has_table("conversations"):
        op.create_table(
            "conversations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False, server_default="New chat"),
            sa.Column("model", sa.String(120), nullable=False, server_default=""),
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_conversations_owner_id", "conversations", ["owner_id"])
        op.create_index("ix_conversations_owner_updated", "conversations", ["owner_id", "updated_at"])
        op.create_index("ix_conversations_updated_at", "conversations", ["updated_at"])

    if not _has_table("messages"):
        op.create_table(
            "messages",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(20), nullable=False),
            sa.Column("content", sa.Text, nullable=False, server_default=""),
            sa.Column("model", sa.String(120), nullable=False, server_default=""),
            sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
            sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
            sa.Column("latency_ms", sa.Integer, nullable=False, server_default="0"),
            sa.Column("error_code", sa.String(60), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])
        op.create_index("ix_messages_owner_id", "messages", ["owner_id"])
        op.create_index("ix_messages_conversation_created", "messages", ["conversation_id", "created_at"])

    if not _has_table("encrypted_credentials"):
        op.create_table(
            "encrypted_credentials",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("encrypted_value", sa.Text, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_encrypted_credentials_owner_id", "encrypted_credentials", ["owner_id"])
        op.create_index("ix_encrypted_credentials_owner_provider", "encrypted_credentials", ["owner_id", "provider"])

    if not _has_table("user_github_connections"):
        op.create_table(
            "user_github_connections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("installation_id", sa.BigInteger, nullable=False, unique=True),
            sa.Column("account_login", sa.String(100), nullable=False),
            sa.Column("account_type", sa.String(30), nullable=False, server_default="User"),
            sa.Column("credential_id", sa.String(36), sa.ForeignKey("encrypted_credentials.id", ondelete="SET NULL"), nullable=True),
            sa.Column("permissions", sa.String(500), nullable=False, server_default=""),
            sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_user_github_connections_user_id", "user_github_connections", ["user_id"], unique=True)
        op.create_index("ix_user_github_connections_installation_id", "user_github_connections", ["installation_id"], unique=True)

    if not _has_table("github_repository_access"):
        op.create_table(
            "github_repository_access",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("connection_id", sa.String(36), sa.ForeignKey("user_github_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("github_repository_id", sa.BigInteger, nullable=False),
            sa.Column("full_name", sa.String(200), nullable=False),
            sa.Column("default_branch", sa.String(200), nullable=False, server_default="main"),
            sa.Column("private", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("description", sa.Text, nullable=True),
            sa.Column("permissions", sa.String(500), nullable=False, server_default=""),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("owner_id", "full_name", name="uq_github_repository_access_owner_name"),
        )
        op.create_index("ix_github_repository_access_owner_id", "github_repository_access", ["owner_id"])
        op.create_index("ix_github_repository_access_connection_id", "github_repository_access", ["connection_id"])
        op.create_index("ix_github_repository_access_owner", "github_repository_access", ["owner_id"])

    if not _has_table("agent_tasks"):
        op.create_table(
            "agent_tasks",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("repository_full_name", sa.String(200), nullable=False),
            sa.Column("base_branch", sa.String(200), nullable=False),
            sa.Column("task_type", sa.String(20), nullable=False, server_default="edit"),
            sa.Column("prompt", sa.Text, nullable=False),
            sa.Column("model", sa.String(120), nullable=False, server_default=""),
            sa.Column("status", sa.String(30), nullable=False, server_default="queued"),
            sa.Column("plan", sa.Text, nullable=False, server_default=""),
            sa.Column("summary", sa.Text, nullable=False, server_default=""),
            sa.Column("error", sa.Text, nullable=True),
            sa.Column("work_branch", sa.String(200), nullable=True),
            sa.Column("commit_sha", sa.String(64), nullable=True),
            sa.Column("pull_request_url", sa.String(500), nullable=True),
            sa.Column("pull_request_number", sa.Integer, nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("approved_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("cancel_requested", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("tool_calls", sa.Integer, nullable=False, server_default="0"),
            sa.Column("commit_idempotency_key", sa.String(120), nullable=True),
            sa.Column("pr_idempotency_key", sa.String(120), nullable=True),
            sa.Column("tests_run", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("tests_summary", sa.Text, nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "status IN ('queued','planning','inspecting','patching','testing','awaiting_approval',"
                "'approved','committing','completed','failed','cancelled')",
                name="ck_agent_tasks_status",
            ),
        )
        op.create_index("ix_agent_tasks_owner_id", "agent_tasks", ["owner_id"])
        op.create_index("ix_agent_tasks_owner_created", "agent_tasks", ["owner_id", "created_at"])
        op.create_index("ix_agent_tasks_owner_status", "agent_tasks", ["owner_id", "status"])

    if not _has_table("agent_task_events"):
        op.create_table(
            "agent_task_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("message", sa.Text, nullable=False, server_default=""),
            sa.Column("details", sa.Text, nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_task_events_task_id", "agent_task_events", ["task_id"])
        op.create_index("ix_agent_task_events_owner_id", "agent_task_events", ["owner_id"])
        op.create_index("ix_agent_task_events_task_created", "agent_task_events", ["task_id", "created_at"])

    if not _has_table("agent_workspaces"):
        op.create_table(
            "agent_workspaces",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("repository_full_name", sa.String(200), nullable=False),
            sa.Column("base_branch", sa.String(200), nullable=False),
            sa.Column("base_sha", sa.String(64), nullable=False, server_default=""),
            sa.Column("work_branch", sa.String(200), nullable=False, server_default=""),
            sa.Column("status", sa.String(30), nullable=False, server_default="active"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_agent_workspaces_task_id", "agent_workspaces", ["task_id"], unique=True)
        op.create_index("ix_agent_workspaces_owner_id", "agent_workspaces", ["owner_id"])

    if not _has_table("agent_file_changes"):
        op.create_table(
            "agent_file_changes",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("agent_workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("path", sa.String(500), nullable=False),
            sa.Column("change_type", sa.String(20), nullable=False, server_default="modify"),
            sa.Column("old_content", sa.Text, nullable=True),
            sa.Column("new_content", sa.Text, nullable=True),
            sa.Column("diff", sa.Text, nullable=False, server_default=""),
            sa.Column("additions", sa.Integer, nullable=False, server_default="0"),
            sa.Column("deletions", sa.Integer, nullable=False, server_default="0"),
            sa.Column("status", sa.String(20), nullable=False, server_default="proposed"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_file_changes_task_id", "agent_file_changes", ["task_id"])
        op.create_index("ix_agent_file_changes_workspace_id", "agent_file_changes", ["workspace_id"])
        op.create_index("ix_agent_file_changes_owner_id", "agent_file_changes", ["owner_id"])
        op.create_index("ix_agent_file_changes_task", "agent_file_changes", ["task_id"])

    if not _has_table("usage_events"):
        op.create_table(
            "usage_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("request_id", sa.String(64), nullable=False),
            sa.Column("provider", sa.String(60), nullable=False, server_default=""),
            sa.Column("model", sa.String(120), nullable=False, server_default=""),
            sa.Column("kind", sa.String(30), nullable=False, server_default="chat"),
            sa.Column("conversation_id", sa.String(36), nullable=True),
            sa.Column("api_key_id", sa.String(36), nullable=True),
            sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
            sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
            sa.Column("latency_ms", sa.Integer, nullable=False, server_default="0"),
            sa.Column("status", sa.String(20), nullable=False, server_default="success"),
            sa.Column("error_code", sa.String(80), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_usage_events_owner_id", "usage_events", ["owner_id"])
        op.create_index("ix_usage_events_owner_created", "usage_events", ["owner_id", "created_at"])
        op.create_index("ix_usage_events_request_id", "usage_events", ["request_id"])

    if not _has_table("audit_logs"):
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("action", sa.String(80), nullable=False),
            sa.Column("resource_type", sa.String(60), nullable=False, server_default=""),
            sa.Column("resource_id", sa.String(120), nullable=False, server_default=""),
            sa.Column("details", sa.Text, nullable=False, server_default="{}"),
            sa.Column("ip_address", sa.String(64), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
        op.create_index("ix_audit_logs_actor_created", "audit_logs", ["actor_id", "created_at"])
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"])

    if not _has_table("api_keys"):
        op.create_table(
            "api_keys",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("prefix", sa.String(20), nullable=False),
            sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("scopes", sa.String(300), nullable=False, server_default="chat:read,chat:write"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("rate_limit_per_minute", sa.Integer, nullable=False, server_default="30"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_api_keys_owner_id", "api_keys", ["owner_id"])
        op.create_index("ix_api_keys_prefix", "api_keys", ["prefix"])
        op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    if not _has_table("user_settings"):
        op.create_table(
            "user_settings",
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("language", sa.String(10), nullable=False, server_default="en"),
            sa.Column("theme", sa.String(20), nullable=False, server_default="dark"),
            sa.Column("email_notifications", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if not _has_table("notifications"):
        op.create_table(
            "notifications",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("body", sa.Text, nullable=False, server_default=""),
            sa.Column("kind", sa.String(40), nullable=False, server_default="info"),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_notifications_owner_id", "notifications", ["owner_id"])
        op.create_index("ix_notifications_owner_created", "notifications", ["owner_id", "created_at"])

    for table, column in (
        ("conversations", "owner_id"),
        ("messages", "owner_id"),
        ("encrypted_credentials", "owner_id"),
        ("user_github_connections", "user_id"),
        ("github_repository_access", "owner_id"),
        ("agent_tasks", "owner_id"),
        ("agent_task_events", "owner_id"),
        ("agent_workspaces", "owner_id"),
        ("agent_file_changes", "owner_id"),
        ("usage_events", "owner_id"),
        ("api_keys", "owner_id"),
        ("user_settings", "owner_id"),
        ("notifications", "owner_id"),
    ):
        _enable_rls(table, column)


def downgrade() -> None:
    for table in (
        "notifications",
        "user_settings",
        "api_keys",
        "audit_logs",
        "usage_events",
        "agent_file_changes",
        "agent_workspaces",
        "agent_task_events",
        "agent_tasks",
        "github_repository_access",
        "user_github_connections",
        "encrypted_credentials",
        "messages",
        "conversations",
    ):
        if op.get_bind().dialect.name == "postgresql":
            op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
        op.drop_table(table)
    # User columns are left in place to avoid destructive data loss.
