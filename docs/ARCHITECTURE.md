# Architecture

## System boundaries
- Next.js frontend: presentation and browser-side API calls.
- FastAPI: identity, authorization, projects, repository metadata, AI-provider gateway and orchestration APIs.
- SQL database: users, sessions, projects, repository submissions, per-user repository indexes, global/user/project knowledge documents and chunks. SQLite is for local development; PostgreSQL is the target relational database.
- Alembic: explicit, versioned schema changes. The API does not run create_all() at startup.
- PostgreSQL Row-Level Security: tenant policies protect projects, repository submissions, repository index/file/chunk records and knowledge documents/chunks. Global knowledge is readable by authenticated tenants; only an admin-authorized transaction may write it.
- AI provider: OpenAI-compatible endpoint configured only on the server.
- GitHub integration: Super Admin-only OAuth manages the platform's primary credential and global repository catalog. Normal-user source indexing is separate and accepts only each user's own public repository submissions.
- Repository indexer: retrieves a bounded public source ZIP archive, filters generated/binary/sensitive paths, redacts common secret patterns, detects languages, chunks text and stores it under owner-scoped RLS. It never executes repository code.

## Tenant boundaries
1. User identity is global; normal users are created with role=user.
2. Every project and repository submission carries a non-null owner_id referencing users.id.
3. Application queries filter by the authenticated owner ID.
4. PostgreSQL RLS applies to projects, repository_submissions, repository_indexes, repository_files, repository_chunks and knowledge documents/chunks with explicit SELECT and write policies. Missing tenant context denies access.
5. The API sets app.current_user_id transaction-locally only after validating the signed access token and matching live AuthSession row. The context resets at transaction end.
6. AuthSession records remain protected by authenticated application queries and explicit user_id filters; global admin endpoints do not expose session records.
7. The primary GitHub credential and global repository catalog are Super Admin-only; user-submitted public repository indexes are private to their owner.
8. Global knowledge is owned by its publishing Super Admin, readable across tenants, and writable only with a transaction-local admin authorization flag. User/project knowledge remains owner-scoped.
9. Chat context retrieval includes only global knowledge, the caller's private knowledge, selected owned-project knowledge, and an explicitly selected owned repository index.
10. Arbitrary source code is never executed in the API process.

## Database migrations
- Apply schema changes from backend/ with alembic upgrade head.
- The initial migration detects and adopts existing prototype tables created by the earlier SQLAlchemy create_all() setup, and adds missing indexes without recreating existing tables.
- Production API startup never creates or alters schema.
- PostgreSQL RLS is enabled only on PostgreSQL; SQLite remains useful for local unit/integration tests.
- The CI pipeline runs migrations against PostgreSQL and exercises RLS using a separate non-superuser application role.

## Planned extensions
Semantic/vector retrieval, background indexing workers, incremental refresh, per-user private-repository OAuth, admin approval workflow, audit events, isolated runner and deployment automation remain planned extensions.

## Platform v1.0 modules
- `backend/app/services/ai_gateway.py`: provider adapter interface + OpenAI-compatible adapter (streaming, timeout, retry, normalized errors, SSRF validation).
- `backend/app/services/github_app.py`: GitHub App JWT, installation tokens, paginated API calls, rate-limit mapping, branch/tree/file/commit/PR/issue operations, webhook HMAC verification.
- `backend/app/services/agent_runtime.py`: agent state machine, tool allowlist/budget, JSON patch validation, secret scan, diff generation, workspace persistence.
- `backend/app/services/sandbox.py`: sandbox adapter interface; disabled implementation.
- `backend/app/services/telemetry.py`: redacted logging, request IDs, rate limiter, audit helper.
- `backend/app/api/`: `routes.py` (auth, projects, repository indexing, knowledge), `chat_routes.py`, `github_routes.py`, `agent_routes.py`, `account_routes.py`, `admin_routes.py`.
- New tables: `conversations`, `messages`, `encrypted_credentials`, `user_github_connections`, `github_repository_access`, `agent_tasks`, `agent_task_events`, `agent_workspaces`, `agent_file_changes`, `usage_events`, `audit_logs`, `api_keys`, `user_settings`, `notifications`.
- Frontend `frontend/src/app/`: `/` landing, `/login`, `/signup`, `/dashboard`, `/chat`, `/agent`, `/repositories`, `/models`, `/usage`, `/settings`, `/admin`; shared `Shell` layout with English/Bengali strings.
