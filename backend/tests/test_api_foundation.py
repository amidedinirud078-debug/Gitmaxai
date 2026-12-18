import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import User

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_auth_project_isolation_and_admin_boundary():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post(
                "/api/v1/auth/register",
                json={"email": "first@example.com", "password": "correct-horse-123"},
            )
            assert first.status_code == 201

            duplicate = await client.post(
                "/api/v1/auth/register",
                json={"email": "FIRST@example.com", "password": "correct-horse-123"},
            )
            assert duplicate.status_code == 409

            second = await client.post(
                "/api/v1/auth/register",
                json={"email": "second@example.com", "password": "another-pass-456"},
            )
            assert second.status_code == 201

            first_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "first@example.com", "password": "correct-horse-123"},
            )
            second_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "second@example.com", "password": "another-pass-456"},
            )
            assert first_login.status_code == 200
            assert second_login.status_code == 200

            first_token = first_login.json()["access_token"]
            second_token = second_login.json()["access_token"]
            first_headers = {"Authorization": f"Bearer {first_token}"}
            second_headers = {"Authorization": f"Bearer {second_token}"}

            me = await client.get("/api/v1/auth/me", headers=first_headers)
            assert me.status_code == 200
            assert me.json()["email"] == "first@example.com"

            created = await client.post(
                "/api/v1/projects",
                headers=first_headers,
                json={"name": "Private project", "description": "belongs to first user"},
            )
            assert created.status_code == 201

            first_projects = await client.get("/api/v1/projects", headers=first_headers)
            second_projects = await client.get("/api/v1/projects", headers=second_headers)
            assert len(first_projects.json()) == 1
            assert second_projects.json() == []

            forbidden = await client.get("/api/v1/admin/overview", headers=first_headers)
            assert forbidden.status_code == 403

            # Verify database-backed Super Admin permissions and role management.
            async with session_factory() as db:
                await db.execute(
                    update(User).where(User.email == "first@example.com").values(role="super_admin")
                )
                await db.commit()
            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "first@example.com", "password": "correct-horse-123"},
            )
            assert admin_login.status_code == 200
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            admin_users = await client.get("/api/v1/admin/users", headers=admin_headers)
            assert admin_users.status_code == 200
            assert len(admin_users.json()) == 2

            promoted = await client.patch(
                "/api/v1/admin/users/2/role",
                headers=admin_headers,
                json={"role": "super_admin"},
            )
            assert promoted.status_code == 200
            assert promoted.json()["role"] == "super_admin"

            self_demotion = await client.patch(
                "/api/v1/admin/users/1/role",
                headers=admin_headers,
                json={"role": "user"},
            )
            assert self_demotion.status_code == 409

            demoted = await client.patch(
                "/api/v1/admin/users/2/role",
                headers=admin_headers,
                json={"role": "user"},
            )
            assert demoted.status_code == 200
            assert demoted.json()["role"] == "user"

            # Refresh tokens rotate once and cannot be replayed.
            old_refresh = second_login.json()["refresh_token"]
            rotated = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
            assert rotated.status_code == 200
            assert rotated.json()["refresh_token"] != old_refresh
            replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
            assert replay.status_code == 401

            # Logout revokes the active access token immediately and disables refresh.
            rotated_headers = {"Authorization": f"Bearer {rotated.json()['access_token']}"}
            logout = await client.post("/api/v1/auth/logout", headers=rotated_headers)
            assert logout.status_code == 204
            after_logout = await client.get("/api/v1/auth/me", headers=rotated_headers)
            assert after_logout.status_code == 401
            refresh_after_logout = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": rotated.json()["refresh_token"]},
            )
            assert refresh_after_logout.status_code == 401

            unauthenticated = await client.get("/api/v1/auth/me")
            assert unauthenticated.status_code == 401
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
