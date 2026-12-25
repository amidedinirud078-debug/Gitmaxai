import asyncio
import os
import subprocess
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.mark.asyncio
async def test_alembic_adopts_existing_prototype_tables_without_losing_rows(tmp_path):
    database_file = tmp_path / "prototype.db"
    database_url = f"sqlite+aiosqlite:///{database_file}"
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(320) NOT NULL, "
                "password_hash VARCHAR(255) NOT NULL, role VARCHAR(20) NOT NULL, "
                "created_at DATETIME NOT NULL)"
            ))
            await connection.execute(text(
                "CREATE UNIQUE INDEX ix_users_email ON users (email)"
            ))
            await connection.execute(text(
                "CREATE TABLE auth_sessions (id VARCHAR(64) PRIMARY KEY, user_id INTEGER NOT NULL "
                "REFERENCES users(id) ON DELETE CASCADE, refresh_token_hash VARCHAR(64) NOT NULL, "
                "expires_at DATETIME NOT NULL, refresh_expires_at DATETIME NOT NULL, "
                "revoked_at DATETIME, created_at DATETIME NOT NULL)"
            ))
            await connection.execute(text(
                "CREATE TABLE projects (id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL "
                "REFERENCES users(id) ON DELETE CASCADE, name VARCHAR(120) NOT NULL, "
                "description TEXT NOT NULL, created_at DATETIME NOT NULL)"
            ))
            await connection.execute(text(
                "CREATE INDEX ix_projects_owner_id ON projects (owner_id)"
            ))
            await connection.execute(text(
                "CREATE TABLE repository_submissions (id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL "
                "REFERENCES users(id) ON DELETE CASCADE, url VARCHAR(500) NOT NULL, "
                "status VARCHAR(30) NOT NULL, summary TEXT NOT NULL, created_at DATETIME NOT NULL)"
            ))
            await connection.execute(text(
                "INSERT INTO users (id, email, password_hash, role, created_at) "
                "VALUES (41, 'legacy@example.test', 'existing-hash', 'user', CURRENT_TIMESTAMP)"
            ))
        await engine.dispose()

        env = os.environ.copy()
        env["DATABASE_URL"] = database_url
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr

        verify_engine = create_async_engine(database_url)
        try:
            async with verify_engine.connect() as connection:
                preserved = (await connection.execute(
                    text("SELECT id, email FROM users WHERE id = 41")
                )).one()
                assert preserved.email == "legacy@example.test"
                revision = (await connection.execute(
                    text("SELECT version_num FROM alembic_version")
                )).scalar_one()
                assert revision == "0005_platform_core"
                indexes = (await connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='index'")
                )).scalars().all()
                assert "ix_projects_owner_created" in indexes
                assert "ix_repository_submissions_owner_created" in indexes
                tables = (await connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table'")
                )).scalars().all()
                assert "github_connections" in tables
                assert "github_oauth_states" in tables
                assert "global_repositories" in tables
                assert "repository_indexes" in tables
                assert "repository_files" in tables
                assert "repository_chunks" in tables
                assert "knowledge_documents" in tables
                assert "knowledge_chunks" in tables
                assert "conversations" in tables
                assert "messages" in tables
                assert "user_github_connections" in tables
                assert "encrypted_credentials" in tables
                assert "github_repository_access" in tables
                assert "agent_tasks" in tables
                assert "agent_task_events" in tables
                assert "agent_workspaces" in tables
                assert "agent_file_changes" in tables
                assert "usage_events" in tables
                assert "audit_logs" in tables
                assert "api_keys" in tables
                assert "user_settings" in tables
                assert "notifications" in tables
                user_columns = (await connection.execute(text("PRAGMA table_info(users)"))).all()
                assert "display_name" in {row[1] for row in user_columns}
                assert "status" in {row[1] for row in user_columns}
        finally:
            await verify_engine.dispose()
    finally:
        if engine.sync_engine.pool is not None:
            await engine.dispose()
