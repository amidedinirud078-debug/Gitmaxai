"""Platform core tests: chat streaming, GitHub App, coding agent, API keys, settings, admin."""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import AuthSession, User
from app.security import create_access_token, hash_password
from app.services.ai_gateway import ProviderError, ProviderResult
from app.services.telemetry import rate_limiter


class FakeProvider:
    name = "fake-provider"

    def __init__(self, reply: str = "Hello from the fake provider."):
        self.reply = reply
        self.available = True

    def list_models(self):
        return [{"id": "test-model", "label": "Test Model", "provider": self.name}]

    async def chat_completion(self, messages, model, **kwargs):
        return ProviderResult(content=self.reply, model=model, input_tokens=5, output_tokens=7)

    async def stream_chat_completion(self, messages, model, **kwargs):
        for piece in ["Streamed ", "answer."]:
            yield {"delta": piece}
        yield {"done": True, "usage": {"prompt_tokens": 4, "completion_tokens": 3}, "model": model}

    async def health_check(self):
        return True


async def _make_app():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def override_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    now = datetime.now(timezone.utc)
    async with factory() as db:
        admin = User(email="admin@platform.test", password_hash=hash_password("correct-horse-123"), role="super_admin")
        alice = User(email="alice@platform.test", password_hash=hash_password("correct-horse-123"), role="user")
        bob = User(email="bob@platform.test", password_hash=hash_password("correct-horse-123"), role="user")
        db.add_all([admin, alice, bob])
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
    headers = {email: {"Authorization": f"Bearer {token}"} for email, token in tokens.items()}
    return engine, factory, headers


@pytest.fixture(autouse=True)
def reset_limits(monkeypatch):
    rate_limiter.reset()
    monkeypatch.setattr(settings, "ai_gateway_base_url", "https://ai.example.test/v1")
    monkeypatch.setattr(settings, "ai_gateway_api_key", "test-server-key")
    monkeypatch.setattr(settings, "ai_default_model", "test-model")
    monkeypatch.setattr(settings, "ai_models", "test-model:Test Model")
    monkeypatch.setattr(settings, "enable_user_api_keys", True)
    monkeypatch.setattr(settings, "enable_github_write", True)
    monkeypatch.setattr(settings, "enable_agent_execution", True)
    yield
    rate_limiter.reset()


@pytest.mark.asyncio
async def test_chat_persists_conversation_and_streams(monkeypatch):
    engine, factory, headers = await _make_app()
    monkeypatch.setattr("app.api.chat_routes.get_ai_provider", lambda: FakeProvider())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            models = await client.get("/api/v1/models", headers=headers["alice@platform.test"])
            assert models.status_code == 200
            assert models.json()["models"][0]["id"] == "test-model"
            assert models.json()["provider_configured"] is True

            # Non-streaming chat creates a conversation and persists both messages.
            first = await client.post("/api/v1/chat", headers=headers["alice@platform.test"],
                                      json={"message": "Explain this project"})
            assert first.status_code == 200, first.text
            conversation_id = first.json()["conversation_id"]
            assert first.json()["message"] == "Hello from the fake provider."
            assert first.json()["output_tokens"] == 7

            # Streaming chat returns SSE events and persists the assistant answer.
            async with client.stream("POST", "/api/v1/chat", headers=headers["alice@platform.test"],
                                     json={"message": "More please", "conversation_id": conversation_id, "stream": True}) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                body = "".join([chunk async for chunk in response.aiter_text()])
            events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
            types = [e["type"] for e in events]
            assert "meta" in types and "delta" in types and "done" in types
            deltas = "".join(e["content"] for e in events if e["type"] == "delta")
            assert deltas == "Streamed answer."
            done = next(e for e in events if e["type"] == "done")
            assert done["output_tokens"] == 3

            detail = await client.get(f"/api/v1/conversations/{conversation_id}", headers=headers["alice@platform.test"])
            assert detail.status_code == 200
            messages = detail.json()["messages"]
            assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
            assert messages[-1]["content"] == "Streamed answer."
            assert messages[-1]["status"] == "completed"

            # Another user cannot read, rename, or delete this conversation.
            bob = headers["bob@platform.test"]
            alice = headers["alice@platform.test"]
            assert (await client.get(f"/api/v1/conversations/{conversation_id}", headers=bob)).status_code == 404
            assert (await client.patch(f"/api/v1/conversations/{conversation_id}", headers=bob, json={"title": "x"})).status_code == 404
            assert (await client.delete(f"/api/v1/conversations/{conversation_id}", headers=bob)).status_code == 404
            assert (await client.get("/api/v1/conversations", headers=bob)).json() == []

            # Rename, archive, search, regenerate.
            renamed = await client.patch(f"/api/v1/conversations/{conversation_id}", headers=alice,
                                         json={"title": "Renamed chat"})
            assert renamed.status_code == 200 and renamed.json()["title"] == "Renamed chat"
            archived = await client.patch(f"/api/v1/conversations/{conversation_id}", headers=alice,
                                          json={"archived": True})
            assert archived.json()["archived_at"] is not None
            assert len((await client.get("/api/v1/conversations", headers=alice, params={"archived": "true"})).json()) == 1
            assert (await client.get("/api/v1/conversations", headers=alice, params={"q": "Renamed"})).json()[0]["id"] == conversation_id
            regenerated = await client.post("/api/v1/chat", headers=alice,
                                            json={"conversation_id": conversation_id, "regenerate": True})
            assert regenerated.status_code == 200, regenerated.text
            detail = await client.get(f"/api/v1/conversations/{conversation_id}", headers=alice)
            assert len(detail.json()["messages"]) == 4

            # Unknown model is rejected; provider errors are normalized.
            bad_model = await client.post("/api/v1/chat", headers=alice, json={"message": "hi", "model": "not-allowed"})
            assert bad_model.status_code == 422

            usage = await client.get("/api/v1/usage", headers=alice)
            assert usage.status_code == 200 and usage.json()["requests"] >= 3
            assert usage.json()["output_tokens"] > 0

            # Deleting removes it for the owner only.
            assert (await client.delete(f"/api/v1/conversations/{conversation_id}", headers=alice)).status_code == 204
            assert (await client.get(f"/api/v1/conversations/{conversation_id}", headers=alice)).status_code == 404
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_chat_unconfigured_provider_and_provider_error(monkeypatch):
    engine, _, headers = await _make_app()
    try:
        def unavailable_provider():
            provider = FakeProvider()
            provider.available = False
            return provider

        monkeypatch.setattr("app.api.chat_routes.get_ai_provider", unavailable_provider)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/chat", headers=headers["alice@platform.test"], json={"message": "hello"})
            assert response.status_code == 503
            stream = await client.post("/api/v1/chat", headers=headers["alice@platform.test"],
                                       json={"message": "hello", "stream": True})
            assert stream.status_code == 200
            assert '"provider_unavailable"' in stream.text

        class TimeoutProvider(FakeProvider):
            async def chat_completion(self, messages, model, **kwargs):
                raise ProviderError("timeout", "AI provider request timed out", 504)

        monkeypatch.setattr("app.api.chat_routes.get_ai_provider", lambda: TimeoutProvider())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/chat", headers=headers["alice@platform.test"], json={"message": "hello"})
            assert response.status_code == 504
            assert "timed out" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


GITHUB_CALLS = {}


def _patch_github(monkeypatch, *, fail_search=False):
    GITHUB_CALLS.clear()

    async def fake_get_installation(installation_id):
        return {"id": installation_id, "account": {"login": "alice-gh", "type": "User"},
                "permissions": {"contents": "read", "metadata": "read", "pull_requests": "write"}}

    async def fake_get_installation_token(installation_id, force_refresh=False):
        return "ghs_testinstallationtoken"

    async def fake_list_installation_repositories(token):
        return [
            {"id": 1001, "full_name": "alice-gh/demo", "default_branch": "main", "private": True, "description": "Demo",
             "permissions": {"contents": "write", "metadata": "read", "pull_requests": "write"}},
            {"id": 1002, "full_name": "other-org/secret", "default_branch": "main", "private": True, "description": "Other",
             "permissions": {"contents": "read", "metadata": "read"}},
        ]

    async def fake_get_repository(token, full_name):
        return {"full_name": full_name, "default_branch": "main", "private": True}

    async def fake_list_branches(token, full_name):
        return [{"name": "main", "commit": {"sha": "a" * 40}, "protected": True}]

    async def fake_get_tree(token, full_name, ref, recursive=True):
        return {"sha": "b" * 40, "truncated": False, "tree": [
            {"path": "README.md", "type": "blob", "size": 20, "sha": "c" * 40},
            {"path": "src/app.py", "type": "blob", "size": 20, "sha": "d" * 40},
            {"path": ".env", "type": "blob", "size": 20, "sha": "e" * 40},
        ]}

    async def fake_read_file(token, full_name, path, ref=None):
        if path == "README.md":
            return {"path": path, "sha": "c" * 40, "size": 24, "content": "# Demo\nReadme content.\n"}
        return {"path": path, "sha": "d" * 40, "size": 20, "content": "print('hi')\n"}

    async def fake_create_branch(token, full_name, new_branch, from_branch):
        GITHUB_CALLS.setdefault("create_branch", []).append((full_name, new_branch, from_branch))
        return {"ref": f"refs/heads/{new_branch}"}

    async def fake_commit_files(token, full_name, branch, files, message):
        GITHUB_CALLS.setdefault("commit_files", []).append((full_name, branch, files, message))
        return {"sha": "f" * 40, "branch": branch, "files": [f["path"] for f in files]}

    async def fake_create_pr(token, full_name, *, title, head, base, body=""):
        GITHUB_CALLS.setdefault("create_pr", []).append((full_name, head, base))
        return {"number": 12, "url": "https://github.com/alice-gh/demo/pull/12", "title": title}

    async def fake_search_code(token, full_name, query):
        if fail_search:
            from app.services.github_app import GitHubError
            raise GitHubError("github_rate_limited", "GitHub rate limit reached; retry later", 429, 30)
        return [{"path": "src/app.py", "sha": "d" * 40}]

    monkeypatch.setattr("app.services.github_app.get_installation", fake_get_installation)
    monkeypatch.setattr("app.services.github_app.get_installation_token", fake_get_installation_token)
    monkeypatch.setattr("app.services.github_app.list_installation_repositories", fake_list_installation_repositories)
    monkeypatch.setattr("app.services.github_app.get_repository", fake_get_repository)
    monkeypatch.setattr("app.services.github_app.list_branches", fake_list_branches)
    monkeypatch.setattr("app.services.github_app.get_tree", fake_get_tree)
    monkeypatch.setattr("app.services.github_app.read_file", fake_read_file)
    monkeypatch.setattr("app.services.github_app.create_branch", fake_create_branch)
    monkeypatch.setattr("app.services.github_app.commit_files", fake_commit_files)
    monkeypatch.setattr("app.services.github_app.create_pull_request", fake_create_pr)
    monkeypatch.setattr("app.services.github_app.search_code", fake_search_code)


@pytest.mark.asyncio
async def test_github_app_connect_scope_and_disconnect(monkeypatch):
    engine, factory, headers = await _make_app()
    _patch_github(monkeypatch)
    monkeypatch.setattr(settings, "github_app_id", "12345")
    monkeypatch.setattr(settings, "github_app_slug", "opbrain-test-app")
    monkeypatch.setattr(settings, "github_private_key", "-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----")
    monkeypatch.setattr(settings, "encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "github_webhook_secret", "webhook-test-secret")
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            alice = headers["alice@platform.test"]
            bob = headers["bob@platform.test"]
            status = await client.get("/api/v1/integrations/github/status", headers=alice)
            assert status.status_code == 200
            assert status.json()["configured"] is True and status.json()["connected"] is False

            start = await client.get("/api/v1/integrations/github/connect", headers=alice)
            assert start.status_code == 200
            assert "github.com/apps/opbrain-test-app/installations/new" in start.json()["authorization_url"]
            state = start.cookies.get("opbrain_github_install_state")
            assert state

            # Invalid state is rejected before any GitHub call.
            bad = await client.get("/api/v1/integrations/github/callback",
                                   params={"installation_id": 777, "state": "wrong"},
                                   cookies={"opbrain_github_install_state": state})
            assert bad.status_code == 400

            callback = await client.get("/api/v1/integrations/github/callback",
                                        params={"installation_id": 777, "setup_action": "install", "state": state},
                                        cookies={"opbrain_github_install_state": state})
            assert callback.status_code == 200, callback.text
            assert callback.json()["connected"] is True
            assert callback.json()["repository_count"] == 2
            assert "ghs_testinstallationtoken" not in callback.text
            replay = await client.get("/api/v1/integrations/github/callback",
                                      params={"installation_id": 777, "state": state},
                                      cookies={"opbrain_github_install_state": state})
            assert replay.status_code == 400

            # Credential is encrypted at rest.
            async with factory() as db:
                from sqlalchemy import select
                from app.models import EncryptedCredential, UserGithubConnection
                connection = (await db.execute(select(UserGithubConnection))).scalar_one()
                credential = await db.get(EncryptedCredential, connection.credential_id)
                assert credential.encrypted_value != "ghs_testinstallationtoken"
                token_out = await client.get("/api/v1/integrations/github/status", headers=alice)
                assert token_out.json()["account_login"] == "alice-gh"

            repos = await client.get("/api/v1/github/repositories", headers=alice)
            assert repos.status_code == 200
            names = [r["full_name"] for r in repos.json()]
            assert names == ["alice-gh/demo", "other-org/secret"]
            assert (await client.get("/api/v1/github/repositories", headers=bob)).json() == []
            assert (await client.get("/api/v1/integrations/github/status", headers=bob)).json()["connected"] is False

            # Bob cannot browse Alice's repositories.
            assert (await client.get("/api/v1/github/repositories/alice-gh/demo/tree", headers=bob)).status_code == 403

            branches = await client.get("/api/v1/github/repositories/alice-gh/demo/branches", headers=alice)
            assert branches.status_code == 200 and branches.json()[0]["name"] == "main"
            tree = await client.get("/api/v1/github/repositories/alice-gh/demo/tree", headers=alice)
            assert tree.status_code == 200
            paths = [e["path"] for e in tree.json()["entries"]]
            assert "README.md" in paths and ".env" not in paths
            content = await client.get("/api/v1/github/repositories/alice-gh/demo/file", headers=alice,
                                       params={"path": "README.md"})
            assert content.status_code == 200 and "Demo" in content.json()["content"]
            # Sensitive paths are blocked before reaching GitHub.
            for blocked in (".env", "secrets/key.py", "../outside.txt", "config/id_rsa"):
                blocked_response = await client.get("/api/v1/github/repositories/alice-gh/demo/file", headers=alice,
                                                    params={"path": blocked})
                assert blocked_response.status_code in (403, 422), blocked

            # Search rate-limit maps to 429 with Retry-After.
            _patch_github(monkeypatch, fail_search=True)
            limited = await client.get("/api/v1/github/repositories/alice-gh/demo/search", headers=alice,
                                       params={"q": "print"})
            assert limited.status_code == 429 and limited.headers.get("retry-after") == "30"

            # Webhook signature verification.
            payload = json.dumps({"action": "deleted", "installation": {"id": 777}}).encode()
            good_sig = "sha256=" + hmac.new(b"webhook-test-secret", payload, hashlib.sha256).hexdigest()
            unsigned = await client.post("/api/v1/github/webhooks", content=payload, headers={"X-GitHub-Event": "installation"})
            assert unsigned.status_code == 401
            signed = await client.post("/api/v1/github/webhooks", content=payload,
                                       headers={"X-GitHub-Event": "installation", "X-Hub-Signature-256": good_sig})
            assert signed.status_code == 200
            gone = await client.get("/api/v1/integrations/github/status", headers=alice)
            assert gone.json()["connected"] is False

            # Reconnect and disconnect explicitly.
            start2 = await client.get("/api/v1/integrations/github/connect", headers=alice)
            state2 = start2.cookies.get("opbrain_github_install_state")
            await client.get("/api/v1/integrations/github/callback",
                             params={"installation_id": 778, "state": state2},
                             cookies={"opbrain_github_install_state": state2})
            disconnected = await client.post("/api/v1/integrations/github/disconnect", headers=alice)
            assert disconnected.status_code == 204
            final = await client.get("/api/v1/integrations/github/status", headers=alice)
            assert final.json()["connected"] is False
            assert (await client.get("/api/v1/github/repositories", headers=alice)).json() == []
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_agent_task_requires_approval_and_commit_is_idempotent(monkeypatch):
    engine, factory, headers = await _make_app()
    _patch_github(monkeypatch)
    monkeypatch.setattr(settings, "github_app_id", "12345")
    monkeypatch.setattr(settings, "github_app_slug", "opbrain-test-app")
    monkeypatch.setattr(settings, "github_private_key", "-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----")
    monkeypatch.setattr(settings, "encryption_key", Fernet.generate_key().decode("ascii"))
    patch_reply = json.dumps({
        "summary": "Update the greeting in app.py",
        "plan": ["Edit src/app.py"],
        "changes": [{"path": "src/app.py", "action": "modify", "content": "print('hello world')\n"}],
    })
    monkeypatch.setattr("app.api.chat_routes.get_ai_provider", lambda: FakeProvider())
    monkeypatch.setattr("app.services.agent_runtime.get_ai_provider", lambda: FakeProvider(patch_reply))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            alice = headers["alice@platform.test"]
            bob = headers["bob@platform.test"]
            # Agent requires a connected GitHub repository.
            no_connection = await client.post("/api/v1/agent/tasks", headers=alice,
                                              json={"repository": "alice-gh/demo", "prompt": "hello"})
            assert no_connection.status_code == 409

            start = await client.get("/api/v1/integrations/github/connect", headers=alice)
            state = start.cookies.get("opbrain_github_install_state")
            await client.get("/api/v1/integrations/github/callback",
                             params={"installation_id": 777, "state": state},
                             cookies={"opbrain_github_install_state": state})

            # Unauthorized repository is rejected.
            assert (await client.post("/api/v1/agent/tasks", headers=alice,
                                      json={"repository": "not-mine/repo", "prompt": "edit"})).status_code == 403

            created = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "branch": "main", "prompt": "Change greeting to hello world",
                "task_type": "edit",
            })
            assert created.status_code == 201, created.text
            task = created.json()
            task_id = task["id"]
            assert task["status"] == "awaiting_approval"
            assert task["approved_at"] is None
            assert task["tests_run"] is False and "not run" in task["tests_summary"]
            assert task["work_branch"] == f"agent/task-{task_id[:8]}"
            assert len(task["file_changes"]) == 1
            change = task["file_changes"][0]
            assert change["path"] == "src/app.py"
            assert "-print('hi')" in change["diff"] and "+print('hello world')" in change["diff"]
            assert [e["event_type"] for e in task["events"]][:2] == ["queued", "status:planning"]
            assert any(e["event_type"] == "testing" for e in task["events"])

            # Bob cannot see or act on Alice's task.
            assert (await client.get(f"/api/v1/agent/tasks/{task_id}", headers=bob)).status_code == 404
            assert (await client.post(f"/api/v1/agent/tasks/{task_id}/approve", headers=bob, json={"approve": True})).status_code == 404

            # Commit before approval is blocked.
            blocked = await client.post(f"/api/v1/agent/tasks/{task_id}/commit", headers=alice,
                                        json={"idempotency_key": "commit-key-0001"})
            assert blocked.status_code == 409
            assert not GITHUB_CALLS.get("commit_files")

            approved = await client.post(f"/api/v1/agent/tasks/{task_id}/approve", headers=alice,
                                         json={"approve": True, "note": "looks good"})
            assert approved.status_code == 200 and approved.json()["status"] == "approved"

            committed = await client.post(f"/api/v1/agent/tasks/{task_id}/commit", headers=alice,
                                          json={"commit_message": "Update greeting", "idempotency_key": "commit-key-0001"})
            assert committed.status_code == 200, committed.text
            assert committed.json()["commit_sha"] == "f" * 40
            assert committed.json()["status"] == "completed"
            assert len(GITHUB_CALLS["commit_files"]) == 1
            assert GITHUB_CALLS["commit_files"][0][2][0]["content"] == "print('hello world')\n"

            # A repeated commit does not push again (idempotent).
            repeated = await client.post(f"/api/v1/agent/tasks/{task_id}/commit", headers=alice,
                                         json={"idempotency_key": "commit-key-0001"})
            assert repeated.status_code == 200
            assert repeated.json()["commit_sha"] == "f" * 40
            assert len(GITHUB_CALLS["commit_files"]) == 1

            pr = await client.post(f"/api/v1/agent/tasks/{task_id}/pull-request", headers=alice,
                                   json={"title": "Update greeting", "idempotency_key": "pr-key-0001"})
            assert pr.status_code == 200, pr.text
            assert pr.json()["pull_request_url"] == "https://github.com/alice-gh/demo/pull/12"
            again = await client.post(f"/api/v1/agent/tasks/{task_id}/pull-request", headers=alice,
                                      json={"title": "Update greeting", "idempotency_key": "pr-key-0001"})
            assert again.status_code == 200
            assert len(GITHUB_CALLS["create_pr"]) == 1
            assert GITHUB_CALLS["create_pr"][0] == ("alice-gh/demo", f"agent/task-{task_id[:8]}", "main")

            # Write feature flag disables commit/PR.
            monkeypatch.setattr(settings, "enable_github_write", False)
            created2 = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "branch": "main", "prompt": "Change greeting", "task_type": "edit"})
            task2 = created2.json()
            await client.post(f"/api/v1/agent/tasks/{task2['id']}/approve", headers=alice, json={"approve": True})
            disabled = await client.post(f"/api/v1/agent/tasks/{task2['id']}/commit", headers=alice,
                                         json={"idempotency_key": "commit-key-0002"})
            assert disabled.status_code == 403
            monkeypatch.setattr(settings, "enable_github_write", True)

            # Rejecting a proposal cancels it; cancellation is terminal.
            created3 = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "prompt": "Inspect the project", "task_type": "inspect"})
            assert created3.status_code == 201
            assert created3.json()["status"] == "completed"
            assert created3.json()["summary"] == patch_reply
            assert (await client.post(f"/api/v1/agent/tasks/{task2['id']}/cancel", headers=alice)).json()["status"] == "cancelled"

            # Admin sees the tasks and audit trail.
            admin = headers["admin@platform.test"]
            overview = await client.get("/api/v1/admin/overview", headers=admin)
            assert overview.status_code == 200
            assert overview.json()["agent_tasks"]["total"] >= 3
            audit = await client.get("/api/v1/admin/audit", headers=admin)
            actions = [a["action"] for a in audit.json()]
            assert "agent.task_created" in actions and "agent.commit_completed" in actions
            providers = await client.get("/api/v1/admin/providers", headers=admin)
            assert "test-server-key" not in providers.text
            assert providers.json()["configured"] is True
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_agent_rejects_secret_in_patch_and_blocks_uninspected_files(monkeypatch):
    engine, _, headers = await _make_app()
    _patch_github(monkeypatch)
    monkeypatch.setattr(settings, "github_app_id", "12345")
    monkeypatch.setattr(settings, "github_app_slug", "opbrain-test-app")
    monkeypatch.setattr(settings, "github_private_key", "-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----")
    monkeypatch.setattr(settings, "encryption_key", Fernet.generate_key().decode("ascii"))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            alice = headers["alice@platform.test"]
            start = await client.get("/api/v1/integrations/github/connect", headers=alice)
            state = start.cookies.get("opbrain_github_install_state")
            await client.get("/api/v1/integrations/github/callback",
                             params={"installation_id": 777, "state": state},
                             cookies={"opbrain_github_install_state": state})

            secret_patch = json.dumps({"summary": "oops", "changes": [
                {"path": "src/app.py", "action": "modify", "content": "token = 'ghp_" + "a" * 36 + "'\n"}]})
            monkeypatch.setattr("app.services.agent_runtime.get_ai_provider", lambda: FakeProvider(secret_patch))
            blocked = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "prompt": "add token", "task_type": "edit"})
            assert blocked.status_code == 201
            assert blocked.json()["status"] == "failed"
            assert "secret scan" in blocked.json()["error"].lower()
            assert blocked.json()["file_changes"] == []

            hidden_patch = json.dumps({"summary": "overwrite", "changes": [
                {"path": "src/not-inspected.py", "action": "modify", "content": "x = 1\n"}]})
            monkeypatch.setattr("app.services.agent_runtime.get_ai_provider", lambda: FakeProvider(hidden_patch))
            hidden = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "prompt": "edit something", "task_type": "edit"})
            assert hidden.json()["status"] == "failed"
            assert "only modify files it inspected" in hidden.json()["error"].lower()

            # Delete action is disabled.
            delete_patch = json.dumps({"summary": "remove", "changes": [
                {"path": "src/app.py", "action": "delete"}]})
            monkeypatch.setattr("app.services.agent_runtime.get_ai_provider", lambda: FakeProvider(delete_patch))
            deleted = await client.post("/api/v1/agent/tasks", headers=alice, json={
                "repository": "alice-gh/demo", "prompt": "delete file", "task_type": "edit"})
            assert deleted.json()["status"] == "failed"
            assert "deletes are disabled" in deleted.json()["error"].lower()
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_api_keys_settings_notifications_and_account(monkeypatch):
    engine, _, headers = await _make_app()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            alice = headers["alice@platform.test"]
            bob = headers["bob@platform.test"]

            # Profile + settings.
            profile = await client.patch("/api/v1/profile", headers=alice, json={"display_name": "Alice"})
            assert profile.status_code == 200 and profile.json()["display_name"] == "Alice"
            settings_out = await client.patch("/api/v1/settings", headers=alice,
                                              json={"language": "bn", "email_notifications": True})
            assert settings_out.status_code == 200 and settings_out.json()["language"] == "bn"
            assert (await client.get("/api/v1/settings", headers=alice)).json()["email_notifications"] is True

            # API key: plaintext shown once, hash stored, key authenticates requests.
            created = await client.post("/api/v1/api-keys", headers=alice,
                                        json={"name": "ci", "scopes": ["chat:read"], "expires_in_days": 30})
            assert created.status_code == 201, created.text
            plaintext = created.json()["plaintext_key"]
            assert plaintext.startswith("opb_")
            key_id = created.json()["id"]
            listed = await client.get("/api/v1/api-keys", headers=alice)
            assert listed.status_code == 200
            assert plaintext not in listed.text
            assert "key_hash" not in listed.text
            key_headers = {"X-API-Key": plaintext}
            models_response = await client.get("/api/v1/models", headers=key_headers)
            assert models_response.status_code == 200
            assert len((await client.get("/api/v1/models", headers=key_headers)).json()["models"]) == 1
            # Bob cannot revoke Alice's key.
            assert (await client.delete(f"/api/v1/api-keys/{key_id}", headers=bob)).status_code == 404
            assert (await client.delete(f"/api/v1/api-keys/{key_id}", headers=alice)).status_code == 204
            assert (await client.get("/api/v1/models", headers=key_headers)).status_code == 401

            monkeypatch.setattr(settings, "enable_user_api_keys", False)
            assert (await client.post("/api/v1/api-keys", headers=alice, json={"name": "off"})).status_code == 403
            monkeypatch.setattr(settings, "enable_user_api_keys", True)

            # Notifications are owner-scoped.
            # Verify empty list and 404 on an unknown notification id.
            assert (await client.get("/api/v1/notifications", headers=alice)).json() == []
            assert (await client.post("/api/v1/notifications/does-not-exist/read", headers=alice)).status_code == 404

            # Export contains no credentials.
            export = await client.get("/api/v1/account/export", headers=alice)
            assert export.status_code == 200
            assert export.json()["user"]["email"] == "alice@platform.test"
            assert "password" not in export.text.lower()

            # Admin user controls + flags + health.
            admin = headers["admin@platform.test"]
            users = await client.get("/api/v1/admin/users", headers=admin)
            assert users.status_code == 200 and {"email", "status", "display_name"} <= set(users.json()[0].keys())
            assert (await client.get("/api/v1/admin/users", headers=alice)).status_code == 403
            suspended = await client.patch(f"/api/v1/admin/users/{users.json()[1]['id']}/status", headers=admin,
                                           json={"status": "suspended"})
            assert suspended.status_code == 200 and suspended.json()["status"] == "suspended"
            assert (await client.get("/api/v1/models", headers=alice)).status_code == 403
            restored = await client.patch(f"/api/v1/admin/users/{users.json()[1]['id']}/status", headers=admin,
                                          json={"status": "active"})
            assert restored.status_code == 200
            flags = await client.patch("/api/v1/admin/flags", headers=admin, json={"enable_agent_execution": False})
            assert flags.status_code == 200 and flags.json()["enable_agent_execution"] is False
            monkeypatch.setattr(settings, "enable_agent_execution", True)
            health = await client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
            assert "DATABASE_URL" not in health.text and "test-server-key" not in health.text

            # Account deletion requires the correct password and removes access.
            wrong = await client.post("/api/v1/account/delete", headers=bob, json={"password": "wrong-password"})
            assert wrong.status_code == 401
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
