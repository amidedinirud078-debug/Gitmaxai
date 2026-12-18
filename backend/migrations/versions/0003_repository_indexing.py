"""Add tenant-isolated repository source index tables."""
from alembic import op
import sqlalchemy as sa

revision = "0003_repository_indexing"
down_revision = "0002_github_integration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repository_indexes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("repository_submissions.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("commit_sha", sa.String(length=40), nullable=False),
        sa.Column("default_branch", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="indexed"),
        sa.Column("file_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('indexed', 'failed')", name="ck_repository_indexes_status"),
    )
    op.create_index("ix_repository_indexes_owner_id", "repository_indexes", ["owner_id"])
    op.create_index("ix_repository_indexes_submission_id", "repository_indexes", ["submission_id"], unique=True)
    op.create_index("ix_repository_indexes_owner_created", "repository_indexes", ["owner_id", "created_at"])

    op.create_table(
        "repository_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("index_id", sa.Integer(), sa.ForeignKey("repository_indexes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("language", sa.String(length=50), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha", sa.String(length=40), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_repository_files_index_id", "repository_files", ["index_id"])
    op.create_index("ix_repository_files_owner_id", "repository_files", ["owner_id"])
    op.create_index("ix_repository_files_index_path", "repository_files", ["index_id", "path"], unique=True)
    op.create_index("ix_repository_files_owner_index", "repository_files", ["owner_id", "index_id"])

    op.create_table(
        "repository_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("index_id", sa.Integer(), sa.ForeignKey("repository_indexes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("repository_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content", sa.Text(), nullable=False),
    )
    op.create_index("ix_repository_chunks_index_id", "repository_chunks", ["index_id"])
    op.create_index("ix_repository_chunks_file_id", "repository_chunks", ["file_id"])
    op.create_index("ix_repository_chunks_owner_id", "repository_chunks", ["owner_id"])
    op.create_index("ix_repository_chunks_owner_index", "repository_chunks", ["owner_id", "index_id"])
    op.create_index("ix_repository_chunks_file_order", "repository_chunks", ["file_id", "chunk_index"], unique=True)

    if op.get_bind().dialect.name == "postgresql":
        for table in ("repository_indexes", "repository_files", "repository_chunks"):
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
        for table in ("repository_chunks", "repository_files", "repository_indexes"):
            op.execute(sa.text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
    op.drop_table("repository_chunks")
    op.drop_table("repository_files")
    op.drop_table("repository_indexes")
