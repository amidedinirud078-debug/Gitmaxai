import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.database import SessionLocal
from app.main import app
from app.models import AuthSession, User
from app.security import create_access_token


@pytest.mark.asyncio
async def test_postgres_rls_blocks_cross_tenant_reads_and_writes():
    url = os.getenv("OPBRAIN_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("PostgreSQL tenant-isolation test requires OPBRAIN_TEST_POSTGRES_URL")

    engine = create_async_engine(url, pool_pre_ping=True)
    suffix = uuid.uuid4().hex
    email_a = f"tenant-a-{suffix}@example.test"
    email_b = f"tenant-b-{suffix}@example.test"
    try:
        async with engine.begin() as connection:
            user_a = (await connection.execute(
                text("INSERT INTO users (email, password_hash, role, created_at) "
                     "VALUES (:email, 'test-hash', 'user', now()) RETURNING id"),
                {"email": email_a},
            )).scalar_one()
            user_b = (await connection.execute(
                text("INSERT INTO users (email, password_hash, role, created_at) "
                     "VALUES (:email, 'test-hash', 'user', now()) RETURNING id"),
                {"email": email_b},
            )).scalar_one()

        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(user_a)},
            )
            project_id = (await connection.execute(
                text("INSERT INTO projects (owner_id, name, description, created_at) "
                     "VALUES (:owner, 'tenant-a-private', '', now()) RETURNING id"),
                {"owner": user_a},
            )).scalar_one()
            submission_id = (await connection.execute(
                text("INSERT INTO repository_submissions (owner_id, url, status, summary, created_at) "
                     "VALUES (:owner, 'https://github.com/example/private-a', 'submitted', '', now()) RETURNING id"),
                {"owner": user_a},
            )).scalar_one()
            index_id = (await connection.execute(
                text("INSERT INTO repository_indexes "
                     "(owner_id, submission_id, commit_sha, default_branch, status, file_count, chunk_count, total_bytes, created_at, updated_at) "
                     "VALUES (:owner, :submission, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'main', 'indexed', 1, 1, 10, now(), now()) RETURNING id"),
                {"owner": user_a, "submission": submission_id},
            )).scalar_one()
            file_id = (await connection.execute(
                text("INSERT INTO repository_files (index_id, owner_id, path, language, size, sha, chunk_count) "
                     "VALUES (:index_id, :owner, 'src/main.py', 'Python', 10, 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', 1) RETURNING id"),
                {"index_id": index_id, "owner": user_a},
            )).scalar_one()
            await connection.execute(
                text("INSERT INTO repository_chunks (index_id, file_id, owner_id, chunk_index, content) "
                     "VALUES (:index_id, :file_id, :owner, 0, 'private source text')"),
                {"index_id": index_id, "file_id": file_id, "owner": user_a},
            )

        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(user_b)},
            )
            assert (await connection.execute(
                text("SELECT id FROM projects WHERE id = :project_id"),
                {"project_id": project_id},
            )).all() == []
            assert (await connection.execute(
                text("SELECT id FROM repository_submissions WHERE owner_id = :owner"),
                {"owner": user_a},
            )).all() == []
            for table in ("repository_indexes", "repository_files", "repository_chunks"):
                assert (await connection.execute(
                    text(f"SELECT id FROM {table} WHERE owner_id = :owner"),
                    {"owner": user_a},
                )).all() == []
            assert (await connection.execute(
                text("UPDATE projects SET name = 'tampered' WHERE id = :project_id RETURNING id"),
                {"project_id": project_id},
            )).all() == []
            assert (await connection.execute(
                text("DELETE FROM projects WHERE id = :project_id RETURNING id"),
                {"project_id": project_id},
            )).all() == []

        async with engine.connect() as connection:
            transaction = await connection.begin()
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(user_b)},
            )
            with pytest.raises(DBAPIError):
                await connection.execute(
                    text("INSERT INTO projects (owner_id, name, description, created_at) "
                         "VALUES (:owner, 'forbidden-cross-tenant-write', '', now())"),
                    {"owner": user_a},
                )
            await transaction.rollback()

        # RLS also rejects cross-tenant inserts into every repository-index table.
        forbidden_inserts = [
            (
                "INSERT INTO repository_indexes "
                "(owner_id, submission_id, commit_sha, default_branch, status, file_count, chunk_count, total_bytes, created_at, updated_at) "
                "VALUES (:owner, :submission, 'cccccccccccccccccccccccccccccccccccccccc', 'main', 'indexed', 1, 1, 10, now(), now())",
                {"owner": user_a, "submission": submission_id},
            ),
            (
                "INSERT INTO repository_files (index_id, owner_id, path, language, size, sha, chunk_count) "
                "VALUES (:index_id, :owner, 'cross-tenant.py', 'Python', 10, 'dddddddddddddddddddddddddddddddddddddddd', 1)",
                {"index_id": index_id, "owner": user_a},
            ),
            (
                "INSERT INTO repository_chunks (index_id, file_id, owner_id, chunk_index, content) "
                "VALUES (:index_id, :file_id, :owner, 1, 'forbidden source text')",
                {"index_id": index_id, "file_id": file_id, "owner": user_a},
            ),
        ]
        for statement, params in forbidden_inserts:
            async with engine.connect() as connection:
                transaction = await connection.begin()
                await connection.execute(
                    text("SELECT set_config('app.current_user_id', :tenant, true)"),
                    {"tenant": str(user_b)},
                )
                with pytest.raises(DBAPIError):
                    await connection.execute(text(statement), params)
                await transaction.rollback()

        # Global knowledge is readable to all tenants but only an admin-authorized
        # transaction may create, update or delete it.
        async with engine.begin() as connection:
            admin_id = (await connection.execute(
                text("INSERT INTO users (email, password_hash, role, created_at) "
                     "VALUES (:email, 'test-hash', 'super_admin', now()) RETURNING id"),
                {"email": f"knowledge-admin-{suffix}@example.test"},
            )).scalar_one()
        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(admin_id)},
            )
            await connection.execute(text("SELECT set_config('app.is_super_admin', 'true', true)"))
            global_doc_id = (await connection.execute(
                text("INSERT INTO knowledge_documents "
                     "(owner_id, project_id, title, content, visibility, source_type, created_at, updated_at) "
                     "VALUES (:owner, NULL, 'global test', 'shared architecture note', 'global', 'manual', now(), now()) "
                     "RETURNING id"),
                {"owner": admin_id},
            )).scalar_one()
            await connection.execute(
                text("INSERT INTO knowledge_chunks (document_id, owner_id, chunk_index, content) "
                     "VALUES (:doc, :owner, 0, 'shared architecture note')"),
                {"doc": global_doc_id, "owner": admin_id},
            )
        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(user_b)},
            )
            assert (await connection.execute(
                text("SELECT id FROM knowledge_documents WHERE id = :doc"),
                {"doc": global_doc_id},
            )).scalar_one() == global_doc_id
            assert (await connection.execute(
                text("SELECT id FROM knowledge_chunks WHERE document_id = :doc"),
                {"doc": global_doc_id},
            )).scalar_one() is not None
            assert (await connection.execute(
                text("UPDATE knowledge_documents SET title = 'tampered' WHERE id = :doc RETURNING id"),
                {"doc": global_doc_id},
            )).all() == []
            assert (await connection.execute(
                text("DELETE FROM knowledge_documents WHERE id = :doc RETURNING id"),
                {"doc": global_doc_id},
            )).all() == []
        async with engine.connect() as connection:
            transaction = await connection.begin()
            await connection.execute(
                text("SELECT set_config('app.current_user_id', :tenant, true)"),
                {"tenant": str(user_b)},
            )
            with pytest.raises(DBAPIError):
                await connection.execute(
                    text("INSERT INTO knowledge_documents "
                         "(owner_id, project_id, title, content, visibility, source_type, created_at, updated_at) "
                         "VALUES (:owner, NULL, 'fake global', 'not allowed', 'global', 'manual', now(), now())"),
                    {"owner": user_b},
                )
            await transaction.rollback()

        # Exercise the real FastAPI dependency: a validated session installs the
        # transaction-local tenant ID before project queries reach PostgreSQL.
        now = datetime.now(timezone.utc)
        async with SessionLocal() as db:
            db_user_a = User(email=f"api-a-{suffix}@example.test", password_hash="test-hash", role="user")
            db_user_b = User(email=f"api-b-{suffix}@example.test", password_hash="test-hash", role="user")
            db.add_all([db_user_a, db_user_b])
            await db.flush()
            session_a = AuthSession(
                id=secrets.token_urlsafe(32), user_id=db_user_a.id,
                refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                expires_at=now + timedelta(minutes=30),
                refresh_expires_at=now + timedelta(days=1),
            )
            session_b = AuthSession(
                id=secrets.token_urlsafe(32), user_id=db_user_b.id,
                refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                expires_at=now + timedelta(minutes=30),
                refresh_expires_at=now + timedelta(days=1),
            )
            db.add_all([session_a, session_b])
            await db.commit()
            token_a = create_access_token(db_user_a.id, db_user_a.role, session_a.id)
            token_b = create_access_token(db_user_b.id, db_user_b.role, session_b.id)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/api/v1/projects",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"name": "API private project", "description": "tenant A"},
            )
            assert created.status_code == 201
            project_id = created.json()["id"]
            other_tenant = await client.get(
                "/api/v1/projects",
                headers={"Authorization": f"Bearer {token_b}"},
            )
            assert other_tenant.status_code == 200
            assert other_tenant.json() == []
            cross_delete = await client.delete(
                f"/api/v1/projects/{project_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
            assert cross_delete.status_code == 404
    finally:
        await engine.dispose()
