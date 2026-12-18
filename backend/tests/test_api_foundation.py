import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app
from app.models import AuthSession, User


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
            first = await client.post("/api/v1/auth/register", json={"email": "first@example.com", "password": "correct-horse-123"})
            assert first.status_code == 201
            duplicate = await client.post("/api/v1/auth/register", json={"email": "FIRST@example.com", "password": "correct-horse-123"})
            assert duplicate.status_code == 409
            second = await client.post("/api/v1/auth/register", json={"email": "second@example.com", "password": "another-pass-456"})
            assert second.status_code == 201

            first_login = await client.post("/api/v1/auth/login", json={"email": "first@example.com", "password": "correct-horse-123"})
            assert first_login.status_code == 200
            first_headers = {"Authorization": f"Bearer {first_login.json()['access_token']}"}
            first_cookie = first_login.cookies.get("opbrain_refresh")
            assert first_cookie
            assert "httponly" in first_login.headers.get("set-cookie", "").lower()
            assert "refresh_token" not in first_login.json()

            second_login = await client.post("/api/v1/auth/login", json={"email": "second@example.com", "password": "another-pass-456"})
            assert second_login.status_code == 200
            second_headers = {"Authorization": f"Bearer {second_login.json()['access_token']}"}
            second_cookie = second_login.cookies.get("opbrain_refresh")
            assert second_cookie

            me = await client.get("/api/v1/auth/me", headers=first_headers)
            assert me.status_code == 200 and me.json()["email"] == "first@example.com"
            created = await client.post("/api/v1/projects", headers=first_headers, json={"name": "Private project", "description": "belongs to first user"})
            assert created.status_code == 201
            assert len((await client.get("/api/v1/projects", headers=first_headers)).json()) == 1
            assert (await client.get("/api/v1/projects", headers=second_headers)).json() == []
            assert (await client.get("/api/v1/admin/overview", headers=first_headers)).status_code == 403

            # Two separate login sessions are visible only to their owner.
            sessions = await client.get("/api/v1/auth/sessions", headers=second_headers)
            assert sessions.status_code == 200 and len(sessions.json()) == 1
            assert sessions.json()[0]["is_current"] is True
            assert (await client.get("/api/v1/auth/sessions", headers=first_headers)).status_code == 200

            # An untrusted browser origin cannot rotate a cookie-backed session.
            blocked_origin = await client.post(
                "/api/v1/auth/refresh",
                cookies={"opbrain_refresh": second_cookie},
                headers={"Origin": "https://evil.example"},
            )
            assert blocked_origin.status_code == 403

            # Refresh rotates the HttpOnly cookie; replaying the old cookie fails.
            rotated = await client.post("/api/v1/auth/refresh", cookies={"opbrain_refresh": second_cookie})
            assert rotated.status_code == 200
            new_cookie = rotated.cookies.get("opbrain_refresh")
            assert new_cookie and new_cookie != second_cookie
            replay = await client.post("/api/v1/auth/refresh", cookies={"opbrain_refresh": second_cookie})
            assert replay.status_code == 401

            # Revoke a session belonging to this user; other users cannot revoke it.
            first_session_id = (await client.get("/api/v1/auth/sessions", headers=first_headers)).json()[0]["id"]
            wrong_owner = await client.delete(f"/api/v1/auth/sessions/{first_session_id}", headers=second_headers)
            assert wrong_owner.status_code == 404

            # A user can revoke one of their own sessions; it becomes unusable immediately.
            first_session_id = (await client.get("/api/v1/auth/sessions", headers=first_headers)).json()[0]["id"]
            wrong_owner = await client.delete(f"/api/v1/auth/sessions/{first_session_id}", headers=second_headers)
            assert wrong_owner.status_code == 404
            own_revoke = await client.delete(f"/api/v1/auth/sessions/{first_session_id}", headers=first_headers)
            assert own_revoke.status_code == 204
            assert (await client.get("/api/v1/auth/me", headers=first_headers)).status_code == 401

            # Logout-all revokes every session for this account.
            logout_all = await client.post("/api/v1/auth/logout-all", headers=second_headers)
            assert logout_all.status_code == 204
            assert (await client.get("/api/v1/auth/me", headers=second_headers)).status_code == 401
            assert (await client.post("/api/v1/auth/refresh", cookies={"opbrain_refresh": new_cookie})).status_code == 401

            # Admin controls are based on current DB role, never user-controlled registration data.
            async with session_factory() as db:
                await db.execute(update(User).where(User.email == "first@example.com").values(role="super_admin"))
                await db.commit()
            admin_login = await client.post("/api/v1/auth/login", json={"email": "first@example.com", "password": "correct-horse-123"})
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            admin_users = await client.get("/api/v1/admin/users", headers=admin_headers)
            assert admin_users.status_code == 200 and len(admin_users.json()) == 2
            promoted = await client.patch("/api/v1/admin/users/2/role", headers=admin_headers, json={"role": "super_admin"})
            assert promoted.status_code == 200 and promoted.json()["role"] == "super_admin"
            self_demotion = await client.patch("/api/v1/admin/users/1/role", headers=admin_headers, json={"role": "user"})
            assert self_demotion.status_code == 409
            demoted = await client.patch("/api/v1/admin/users/2/role", headers=admin_headers, json={"role": "user"})
            assert demoted.status_code == 200 and demoted.json()["role"] == "user"

            unauthenticated = await client.get("/api/v1/auth/me")
            assert unauthenticated.status_code == 401
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
