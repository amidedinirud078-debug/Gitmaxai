import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import AuthSession, GlobalRepository, GithubConnection, User
from app.security import create_access_token
from app.services.github_crypto import decrypt_token
from app.services.github_inspector import inspect_public_repo
from app.services.github_oauth import revoke_token
from fastapi import HTTPException


@pytest.mark.asyncio
async def test_admin_github_oauth_and_global_catalog_are_admin_only(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "github_client_id", "test-client-id")
    monkeypatch.setattr(settings, "github_client_secret", "test-client-secret")
    monkeypatch.setattr(settings, "github_redirect_uri", "http://test/api/v1/admin/github/callback")
    monkeypatch.setattr(settings, "github_token_encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "github_expected_login", "opbrain-owner")

    async def fake_exchange_code(code):
        assert code == "test-code"
        return {"access_token": "github-secret-token", "scope": "repo,read:user"}

    async def fake_github_user(token):
        assert token == "github-secret-token"
        return {"id": 98765, "login": "opbrain-owner"}

    async def fake_get_repository(full_name, token):
        assert token == "github-secret-token"
        assert full_name == "org/private-project"
        return {
            "full_name": "Org/private-project",
            "html_url": "https://github.com/Org/private-project",
            "default_branch": "main",
            "private": True,
            "visibility": "private",
            "description": "Admin-only global repository",
        }

    monkeypatch.setattr("app.api.routes.exchange_code", fake_exchange_code)
    monkeypatch.setattr("app.api.routes.github_user", fake_github_user)
    monkeypatch.setattr("app.api.routes.get_repository", fake_get_repository)
    revoked = []

    async def fake_revoke_token(token):
        revoked.append(token)

    monkeypatch.setattr("app.api.routes.revoke_token", fake_revoke_token)

    async def fake_inspect_public_repo(url):
        assert url == "https://github.com/example/public-demo"
        return {
            "full_name": "example/public-demo",
            "html_url": "https://github.com/example/public-demo",
            "default_branch": "main",
            "description": "Public demo",
            "language": "Python",
            "visibility": "public",
            "summary": "Public repository metadata retrieved.",
        }

    monkeypatch.setattr("app.api.routes.inspect_public_repo", fake_inspect_public_repo)

    now = datetime.now(timezone.utc)
    async with session_factory() as db:
        admin = User(email="github-admin@example.test", password_hash="hash", role="super_admin")
        user = User(email="github-user@example.test", password_hash="hash", role="user")
        db.add_all([admin, user])
        await db.flush()
        admin_session = AuthSession(
            id="github-admin-session",
            user_id=admin.id,
            refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
            expires_at=now + timedelta(minutes=30),
            refresh_expires_at=now + timedelta(days=1),
        )
        user_session = AuthSession(
            id="github-user-session",
            user_id=user.id,
            refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
            expires_at=now + timedelta(minutes=30),
            refresh_expires_at=now + timedelta(days=1),
        )
        db.add_all([admin_session, user_session])
        await db.commit()
        admin_token = create_access_token(admin.id, admin.role, admin_session.id)
        user_token = create_access_token(user.id, user.role, user_session.id)

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    user_headers = {"Authorization": f"Bearer {user_token}"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            forbidden = await client.get("/api/v1/admin/github/connect", headers=user_headers)
            assert forbidden.status_code == 403

            started = await client.get("/api/v1/admin/github/connect", headers=admin_headers)
            assert started.status_code == 200
            assert "github.com/login/oauth/authorize" in started.json()["authorization_url"]
            assert "state=" in started.json()["authorization_url"]
            state = started.cookies.get("opbrain_github_oauth_state")
            assert state

            callback = await client.get(
                "/api/v1/admin/github/callback",
                params={"code": "test-code", "state": state},
                cookies={"opbrain_github_oauth_state": state},
            )
            assert callback.status_code == 200
            assert callback.json() == {
                "connected": True,
                "github_login": "opbrain-owner",
                "scopes": ["repo", "read:user"],
            }
            replay = await client.get(
                "/api/v1/admin/github/callback",
                params={"code": "test-code", "state": state},
                cookies={"opbrain_github_oauth_state": state},
            )
            assert replay.status_code == 400

            async with session_factory() as db:
                connection = (await db.execute(
                    select(GithubConnection).where(GithubConnection.id == "primary")
                )).scalar_one()
                assert connection.encrypted_access_token != "github-secret-token"
                assert decrypt_token(connection.encrypted_access_token) == "github-secret-token"

            status = await client.get("/api/v1/admin/github/connection", headers=admin_headers)
            assert status.status_code == 200
            assert status.json()["connected"] is True
            assert "github-secret-token" not in status.text

            added = await client.post(
                "/api/v1/admin/github/repositories",
                headers=admin_headers,
                json={"full_name": "org/private-project"},
            )
            assert added.status_code == 201
            assert added.json()["visibility"] == "private"
            assert added.json()["full_name"] == "Org/private-project"

            duplicate = await client.post(
                "/api/v1/admin/github/repositories",
                headers=admin_headers,
                json={"full_name": "ORG/PRIVATE-PROJECT"},
            )
            assert duplicate.status_code == 409

            # A normal user can analyze a public repository; the saved submission is owner-scoped.
            analyzed = await client.post(
                "/api/v1/repositories/analyze",
                headers=user_headers,
                json={"url": "https://github.com/example/public-demo"},
            )
            assert analyzed.status_code == 200
            own_submissions = await client.get("/api/v1/repositories", headers=user_headers)
            assert own_submissions.status_code == 200 and len(own_submissions.json()) == 1
            admin_submissions = await client.get("/api/v1/repositories", headers=admin_headers)
            assert admin_submissions.status_code == 200 and admin_submissions.json() == []

            # Normal users cannot see the Super Admin's global private catalog.
            user_global = await client.get("/api/v1/admin/github/repositories", headers=user_headers)
            assert user_global.status_code == 403
            user_connection = await client.get("/api/v1/admin/github/connection", headers=user_headers)
            assert user_connection.status_code == 403

            catalog = await client.get("/api/v1/admin/github/repositories", headers=admin_headers)
            assert catalog.status_code == 200 and len(catalog.json()) == 1

            deleted = await client.delete(
                f"/api/v1/admin/github/repositories/{added.json()['id']}",
                headers=admin_headers,
            )
            assert deleted.status_code == 204
            disconnected = await client.delete(
                "/api/v1/admin/github/connection",
                headers=admin_headers,
            )
            assert disconnected.status_code == 204
            assert revoked == ["github-secret-token"]
            final_status = await client.get("/api/v1/admin/github/connection", headers=admin_headers)
            assert final_status.json() == {"connected": False, "github_login": None, "scopes": []}
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_public_repo_inspector_rejects_ambiguous_urls_before_network():
    for url in (
        "https://user@github.com/org/repo",
        "https://github.com/org/repo?redirect=evil.example",
        "https://github.com//org/repo",
        "http://github.com/org/repo",
        "https://github.com/org/repo/extra",
    ):
        with pytest.raises(HTTPException) as exc:
            await inspect_public_repo(url)
        assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_github_token_revocation_uses_oauth_app_grant_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "github_client_id", "oauth-client")
    monkeypatch.setattr(settings, "github_client_secret", "oauth-secret")
    captured = {}

    class FakeResponse:
        status_code = 204

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            captured["client_options"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def request(self, method, url, **kwargs):
            captured.update({"method": method, "url": url, **kwargs})
            return FakeResponse()

    monkeypatch.setattr("app.services.github_oauth.httpx.AsyncClient", FakeAsyncClient)
    await revoke_token("access-token-to-revoke")
    assert captured["method"] == "DELETE"
    assert captured["url"] == "https://api.github.com/applications/oauth-client/grant"
    assert captured["json"] == {"access_token": "access-token-to-revoke"}
    assert captured["auth"] == ("oauth-client", "oauth-secret")
