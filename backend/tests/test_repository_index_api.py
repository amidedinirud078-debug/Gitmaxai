import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app
from app.models import AuthSession, RepositorySubmission, User
from app.security import create_access_token


@pytest.mark.asyncio
async def test_repository_index_api_is_owner_scoped(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    indexed_data = {
        "full_name": "example/demo",
        "html_url": "https://github.com/example/demo",
        "default_branch": "main",
        "commit_sha": "c" * 40,
        "files": [{
            "path": "src/main.py",
            "sha": "a" * 40,
            "size": 36,
            "language": "Python",
            "chunks": ["def greet():\n    return 'hello OPBRAIN'\n"],
        }],
        "file_count": 1,
        "chunk_count": 1,
        "total_bytes": 36,
        "limits": {},
    }

    async def fake_index_public_repository(url):
        assert url == "https://github.com/example/demo"
        return indexed_data

    monkeypatch.setattr("app.api.routes.index_public_repository", fake_index_public_repository)
    now = datetime.now(timezone.utc)
    async with session_factory() as db:
        owner = User(email="index-owner@example.test", password_hash="hash", role="user")
        other = User(email="index-other@example.test", password_hash="hash", role="user")
        db.add_all([owner, other])
        await db.flush()
        owner_submission = RepositorySubmission(
            owner_id=owner.id,
            url="https://github.com/example/demo",
            status="analyzed",
            summary="public repository metadata",
        )
        other_submission = RepositorySubmission(
            owner_id=other.id,
            url="https://github.com/example/demo",
            status="analyzed",
            summary="separate owner record",
        )
        db.add_all([owner_submission, other_submission])
        await db.flush()
        sessions = []
        for user in (owner, other):
            session = AuthSession(
                id=secrets.token_urlsafe(32),
                user_id=user.id,
                refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                expires_at=now + timedelta(minutes=30),
                refresh_expires_at=now + timedelta(days=1),
            )
            db.add(session)
            sessions.append(session)
        await db.commit()
        owner_submission_id = owner_submission.id
        other_submission_id = other_submission.id
        owner_token = create_access_token(owner.id, owner.role, sessions[0].id)
        other_token = create_access_token(other.id, other.role, sessions[1].id)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            owner_headers = {"Authorization": f"Bearer {owner_token}"}
            other_headers = {"Authorization": f"Bearer {other_token}"}
            indexed = await client.post(
                f"/api/v1/repositories/{owner_submission_id}/index",
                headers=owner_headers,
            )
            assert indexed.status_code == 200, indexed.text
            assert indexed.json()["index"]["file_count"] == 1
            assert indexed.json()["files"][0]["path"] == "src/main.py"

            details = await client.get(
                f"/api/v1/repositories/{owner_submission_id}/index",
                headers=owner_headers,
            )
            assert details.status_code == 200
            search = await client.get(
                f"/api/v1/repositories/{owner_submission_id}/search",
                headers=owner_headers,
                params={"q": "OPBRAIN"},
            )
            assert search.status_code == 200
            assert search.json()[0]["path"] == "src/main.py"

            assert (await client.get(
                f"/api/v1/repositories/{owner_submission_id}/index",
                headers=other_headers,
            )).status_code == 404
            assert (await client.get(
                f"/api/v1/repositories/{owner_submission_id}/search",
                headers=other_headers,
                params={"q": "OPBRAIN"},
            )).status_code == 404
            assert (await client.post(
                f"/api/v1/repositories/{other_submission_id}/index",
                headers=owner_headers,
            )).status_code == 404
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
