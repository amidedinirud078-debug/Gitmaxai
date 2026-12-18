"""Add global, user and project knowledge storage with tenant RLS."""
from alembic import op
import sqlalchemy as sa

revision = "0004_knowledge"
down_revision = "0003_repository_indexing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="user"),
        sa.Column("source_type", sa.String(length=30), nullable=False, server_default="manual"),
        sa.Column("source_ref", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("visibility IN ('global', 'user', 'project')", name="ck_knowledge_documents_visibility"),
    )
    op.create_index("ix_knowledge_documents_owner_id", "knowledge_documents", ["owner_id"])
    op.create_index("ix_knowledge_documents_owner_visibility", "knowledge_documents", ["owner_id", "visibility"])
    op.create_index("ix_knowledge_documents_project_id", "knowledge_documents", ["project_id"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content", sa.Text(), nullable=False),
    )
    op.create_index("ix_knowledge_chunks_document_id", "knowledge_chunks", ["document_id"])
    op.create_index("ix_knowledge_chunks_owner_id", "knowledge_chunks", ["owner_id"])
    op.create_index("ix_knowledge_chunks_owner_document", "knowledge_chunks", ["owner_id", "document_id"])
    op.create_index("ix_knowledge_chunks_document_order", "knowledge_chunks", ["document_id", "chunk_index"], unique=True)

    if op.get_bind().dialect.name == "postgresql":
        for table in ("knowledge_documents", "knowledge_chunks"):
            op.execute(sa.text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
            op.execute(sa.text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text("""
            CREATE POLICY knowledge_documents_read ON knowledge_documents
            FOR SELECT USING (
                visibility = 'global'
                OR owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer
            )
        """))
        op.execute(sa.text("""
            CREATE POLICY knowledge_documents_write ON knowledge_documents
            FOR ALL
            USING (
                (
                    (owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer AND visibility <> 'global')
                    OR (visibility = 'global' AND current_setting('app.is_super_admin', true) = 'true')
                )
            )
            WITH CHECK (
                (
                    (owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer AND visibility <> 'global')
                    OR (visibility = 'global' AND current_setting('app.is_super_admin', true) = 'true')
                )
            )
        """))
        op.execute(sa.text("""
            CREATE POLICY knowledge_chunks_read ON knowledge_chunks
            FOR SELECT USING (
                owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer
                OR EXISTS (
                    SELECT 1 FROM knowledge_documents d
                    WHERE d.id = knowledge_chunks.document_id AND d.visibility = 'global'
                )
            )
        """))
        op.execute(sa.text("""
            CREATE POLICY knowledge_chunks_write ON knowledge_chunks
            FOR ALL
            USING (
                owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer
                OR (
                    current_setting('app.is_super_admin', true) = 'true'
                    AND EXISTS (
                        SELECT 1 FROM knowledge_documents d
                        WHERE d.id = knowledge_chunks.document_id AND d.visibility = 'global'
                    )
                )
            )
            WITH CHECK (
                (
                    owner_id = NULLIF(current_setting('app.current_user_id', true), '')::integer
                    OR current_setting('app.is_super_admin', true) = 'true'
                )
                AND EXISTS (
                    SELECT 1 FROM knowledge_documents d
                    WHERE d.id = knowledge_chunks.document_id AND d.owner_id = knowledge_chunks.owner_id
                )
            )
        """))


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table, policies in (
            ("knowledge_chunks", ("knowledge_chunks_read", "knowledge_chunks_write")),
            ("knowledge_documents", ("knowledge_documents_read", "knowledge_documents_write")),
        ):
            for policy in policies:
                op.execute(sa.text(f"DROP POLICY IF EXISTS {policy} ON {table}"))
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_documents")
