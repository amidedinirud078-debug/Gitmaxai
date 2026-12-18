import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app
from app.models import AuthSession, Project, User
from app.security import create_access_token


@pytest.mark.asyncio
async def test_global_user_and_project_knowledge_are_isolated():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    now = datetime.now(timezone.utc)
    async with factory() as db:
        admin = User(email="knowledge-admin@example.test", password_hash="hash", role="super_admin")
        alice = User(email="knowledge-alice@example.test", password_hash="hash", role="user")
        bob = User(email="knowledge-bob@example.test", password_hash="hash", role="user")
        db.add_all([admin, alice, bob])
        await db.flush()
        project = Project(owner_id=alice.id, name="Alice project", description="")
        db.add(project)
        await db.flush()
        tokens = {}
        for user in (admin, alice, bob):
            session = AuthSession(
                id=secrets.token_urlsafe(32), user_id=user.id,
                refresh_token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                expires_at=now + timedelta(minutes=30),
                refresh_expires_at=now + timedelta(days=1),
            )
            db.add(session)
            tokens[user.email] = create_access_token(user.id, user.role, session.id)
        await db.commit()
        project_id = project.id

    headers = {
        email: {"Authorization": f"Bearer {token}"}
        for email, token in tokens.items()
    }
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            global_response = await client.post(
                "/api/v1/admin/knowledge",
                headers=headers["knowledge-admin@example.test"],
                json={"title": "Platform rules", "content": "Global architecture guidance for OPBRAIN."},
            )
            assert global_response.status_code == 201, global_response.text
            global_id = global_response.json()["id"]

            assert (await client.post(
                "/api/v1/admin/knowledge",
                headers=headers["knowledge-alice@example.test"],
                json={"title": "Forbidden", "content": "not admin"},
            )).status_code == 403

            alice_response = await client.post(
                "/api/v1/knowledge",
                headers=headers["knowledge-alice@example.test"],
                json={"title": "Alice private", "content": "Alice private project planning notes."},
            )
            assert alice_response.status_code == 201, alice_response.text
            alice_doc_id = alice_response.json()["id"]

            project_response = await client.post(
                "/api/v1/knowledge",
                headers=headers["knowledge-alice@example.test"],
                json={"title": "Project design", "content": "Design notes for Alice only.", "project_id": project_id},
            )
            assert project_response.status_code == 201, project_response.text

            alice_list = await client.get("/api/v1/knowledge", headers=headers["knowledge-alice@example.test"])
            bob_list = await client.get("/api/v1/knowledge", headers=headers["knowledge-bob@example.test"])
            assert {item["id"] for item in alice_list.json()} >= {global_id, alice_doc_id}
            assert global_id in {item["id"] for item in bob_list.json()}
            assert alice_doc_id not in {item["id"] for item in bob_list.json()}

            assert (await client.patch(
                f"/api/v1/knowledge/{global_id}",
                headers=headers["knowledge-bob@example.test"],
                json={"title": "tamper", "content": "tamper"},
            )).status_code == 404
            assert (await client.delete(
                f"/api/v1/knowledge/{global_id}",
                headers=headers["knowledge-bob@example.test"],
            )).status_code == 404

            alice_search = await client.get(
                "/api/v1/knowledge/search", headers=headers["knowledge-alice@example.test"],
                params={"q": "architecture"},
            )
            bob_search = await client.get(
                "/api/v1/knowledge/search", headers=headers["knowledge-bob@example.test"],
                params={"q": "architecture"},
            )
            assert alice_search.status_code == 200 and bob_search.status_code == 200
            assert all(item["visibility"] == "global" for item in bob_search.json())
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
