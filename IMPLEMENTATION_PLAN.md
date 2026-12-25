# Implementation Plan — Complete AI Platform (PRD v1.0)

## 1. Current state
- Stack: FastAPI (Python 3.11+) + SQLAlchemy async + Alembic; Next.js 15 + React 19 + TypeScript + Tailwind.
- Existing: auth (Argon2, session-bound JWT, rotating refresh cookie), projects, public repo metadata + indexing + lexical search, Super Admin-only GitHub OAuth catalog, global/user/project knowledge, non-streaming `/chat`, basic admin users/role.
- Existing tests: 10 backend test modules, PostgreSQL RLS checks, frontend build in CI.

## 2. Gaps against the PRD
- No conversation/message persistence, no streaming SSE, no model list, no cancel/regenerate/rename/archive/search, no usage metering.
- GitHub integration is Super Admin-only OAuth with broad `repo` scope. No per-user GitHub App installation, least-privilege permissions, repository/branch/tree/file access, webhook verification, or API pagination/rate-limit handling.
- No coding agent tasks, tool allowlist, patch/diff workspace, approval gates, or commit/PR flow.
- No admin usage/audit/feature flags, no user settings/notifications/API keys, no account export/delete, no login rate limiting, no security headers / global CSRF origin check, no Render config.

## 3. Proposed architecture (preserve existing)
- Keep FastAPI as the single backend, Next.js as frontend. Add modules, not a rewrite.
- `backend/app/services/ai_gateway.py`: provider adapter interface (`list_models`, `chat_completion`, `stream_chat_completion`, `health_check`), OpenAI-compatible adapter, timeout/retry, SSRF URL guard, usage metering.
- `backend/app/services/github_app.py`: GitHub App JWT + short-lived installation tokens, least-privilege API calls (metadata/content read, content/PR write only on approved actions), pagination, rate-limit handling, webhook HMAC verification.
- `backend/app/services/agent_runtime.py`: allowlisted tool registry, bounded tool-call/time budget, untrusted-content handling, diff generation, secret scan, approval-gated commit/PR with idempotency; sandbox adapter is explicitly disabled (no fake test results).
- `backend/app/services/telemetry.py`: request ID, redacted logging, audit + usage helpers, simple rate limiter.
- New tables (migration `0005_platform_core`): conversations, messages, user GitHub connections + encrypted_credentials + repository access, agent_tasks/events/workspaces/file_changes, usage_events, audit_logs, api_keys, user_settings, notifications. Tenant RLS on owner-scoped tables for PostgreSQL.
- Frontend: app shell with Dashboard, Chat (SSE), Coding Agent, GitHub Repositories, Models, Usage, Settings, Admin; English/Bengali strings; secure token handling in memory only.

## 4. Milestones
1. Config, models, migration 0005, telemetry/security middleware, health.
2. Conversations + messages + AI gateway + streaming chat + usage/models.
3. Per-user GitHub App connect/callback/disconnect, repositories/branches/tree/file/PR/issues, webhook.
4. Agent tasks: plan/inspect/patch/test(diff)/awaiting_approval -> approve -> commit/PR, cancel, budget.
5. Admin dashboard APIs, settings/account, notifications, API keys (flagged).
6. Frontend pages for all workflows.
7. Render config (`render.yaml`, Dockerfiles/build/start), docs, `.env.example`.
8. Tests for auth boundaries, streaming (mock provider), GitHub mocked, agent approval/idempotency, API keys, migration/RLS. Run pytest + frontend build.

## 5. Risks
- GitHub App private key / webhook secret must only live in Render env vars; absent config returns 503, never a secret.
- Commit/PR is irreversible on GitHub: requires explicit approve call + Idempotency-Key + `ENABLE_GITHUB_WRITE`.
- LLM-generated patches can be unsafe: path allowlist, size limits, secret scanning, no secret files, no code execution in web process.
- Render free tier sleeps and has no persistent disk; all state is in PostgreSQL, `alembic upgrade head` runs as pre-deploy step.
- Existing migrations are non-destructive; new migration 0005 is additive and backward compatible.
