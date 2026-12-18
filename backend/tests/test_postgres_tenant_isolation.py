import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine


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
            await connection.execute(
                text("INSERT INTO repository_submissions (owner_id, url, status, summary, created_at) "
                     "VALUES (:owner, 'https://github.com/example/private-a', 'submitted', '', now())"),
                {"owner": user_a},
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
    finally:
        await engine.dispose()
