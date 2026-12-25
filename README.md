# OPBRAIN AI

AI workspace with streaming chat, server-side model gateway, per-user GitHub App integration and an approval-gated coding agent. Deployable on Render with PostgreSQL.

> Never commit secrets. All runtime secrets belong in Render Environment Variables.

## Features

- [x] Email/password auth: Argon2 hashing, session-bound JWT access tokens, rotating HttpOnly refresh cookies, logout/logout-all, session list/revoke, login rate limiting, account suspension
- [x] Static AI chat workspace: conversations (rename, archive, delete, search), SSE streaming, stop generation, regenerate, model selector, Markdown/code copy, persisted messages, usage metering
- [x] Provider adapter layer (`list_models`, `chat_completion`, `stream_chat_completion`, `health_check`) for OpenAI-compatible endpoints (hosted API, vLLM, llama.cpp), with timeout, retry, normalized errors and SSRF guard
- [x] Per-user GitHub App integration: installation flow with single-use state, encrypted credential at rest, selected-repository scope, branch/tree/file read, code search, PR/issue read, webhook HMAC verification, pagination and rate-limit handling, disconnect
- [x] Coding agent: task state machine (`queued → planning → inspecting → patching → testing → awaiting_approval → approved → committing → completed`), allowlisted tools, bounded tool/time budget, secret scanning, path denylist, unified diff preview, explicit approval, idempotent commit and pull request, cancel
- [x] Admin dashboard: users (role/status), usage, agent tasks, audit log, provider status (never secrets), feature flags, system health
- [x] Settings: profile, English/Bengali language preference, theme, notifications, account export, password change, account deletion, feature-flagged API keys (hashed, scoped, expiry, revoke)
- [x] Security: CSRF origin checks, security headers/CSP, rate limiting, log redaction with request IDs, PostgreSQL RLS for tenant tables, audit logs
- [x] Render blueprint (`render.yaml`), migration pre-deploy step, health endpoint, frontend + backend build in CI

## Architecture

- `backend/`: FastAPI + SQLAlchemy (async) + Alembic. Runs on Render as a Python web service.
- `frontend/`: Next.js 15 + React 19 + TypeScript + Tailwind. Runs on Render as a Node web service.
- `backend/migrations/`: versioned additive migrations `0001`–`0005`.
- `render.yaml`: Render Blueprint (API web service, web frontend, PostgreSQL).
- `docs/`: deployment, GitHub App setup, API, security, operations, agent runtime.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API.md](docs/API.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/OPERATIONS.md](docs/OPERATIONS.md), [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md), [docs/GITHUB_APP_SETUP.md](docs/GITHUB_APP_SETUP.md), [docs/CODING_AGENT.md](docs/CODING_AGENT.md), and [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

## Local development

### Backend
```bash
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Health: http://127.0.0.1:8000/api/v1/health

SQLite is the default for local development. For PostgreSQL, set `DATABASE_URL` to a `postgresql://` or `postgresql+asyncpg://` URL and run `alembic upgrade head` before starting.

### Frontend
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```
The frontend calls the API at `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`).

### Tests
```bash
cd backend && pytest
cd frontend && npm run build
```

## Render deployment (short version)

1. Push this repository to GitHub (do not commit `.env`).
2. Create the services from `render.yaml` (New → Blueprint) or manually: one Python web service (`backend/`), one Node web service (`frontend/`), one Render PostgreSQL.
3. Set the secret environment variables in the Render Dashboard (see below and [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md)).
4. Ensure migrations run: `alembic upgrade head` (pre-deploy command, or a one-off job on plans without pre-deploy).
5. Bootstrap the first Super Admin:
   ```bash
   BOOTSTRAP_ADMIN_EMAIL=... BOOTSTRAP_ADMIN_PASSWORD=... python scripts/bootstrap_admin.py
   ```
6. Verify `https://<api-host>/api/v1/health`, sign up/sign in, chat, GitHub connect, and a test task.

### Required Render environment variables (API service)
- Application: `APP_ENV=production`, `APP_BASE_URL`, `CORS_ORIGINS`, `DATABASE_URL`, `APP_SECRET_KEY`, `ENCRYPTION_KEY`
- AI gateway: `AI_GATEWAY_BASE_URL`, `AI_GATEWAY_API_KEY`, `AI_DEFAULT_MODEL`, optional `AI_MODELS`
- GitHub App: `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`
- Optional legacy admin OAuth: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`, `GITHUB_TOKEN_ENCRYPTION_KEY`, `GITHUB_EXPECTED_LOGIN`
- Flags: `ENABLE_GITHUB_WRITE`, `ENABLE_AGENT_EXECUTION`, `ENABLE_USER_API_KEYS`, `MAX_AGENT_TASK_SECONDS`, `MAX_AGENT_TOOL_CALLS`, `MAX_UPLOAD_BYTES`, `RATE_LIMIT_PER_MINUTE`, `LOGIN_RATE_LIMIT_PER_MINUTE`
- Observability: `LOG_LEVEL`, `LOG_REDACTION_ENABLED`

Frontend service: `NEXT_PUBLIC_API_BASE_URL` (public API URL, no secrets).

Full variable names and values guidance: [docs/RENDER_DEPLOYMENT.md](docs/RENDER_DEPLOYMENT.md).

## Security notes
- GitHub write actions (issues, commit, PR) require `ENABLE_GITHUB_WRITE=true`; commit/PR additionally require explicit user approval.
- Repository files are untrusted input. Agent permissions are checked server-side and repository code is never executed in the web process. Sandbox test execution is disabled; test results are never faked.
- GitHub tokens are encrypted with `ENCRYPTION_KEY` (Fernet), never returned to the browser, never logged, never sent to the model.
- Use a non-superuser PostgreSQL runtime role without `BYPASSRLS` for the public API if you manage the database manually.

## Known limitations
- Email verification and email-based password reset are not implemented (no email provider). Users can change their password while signed in; admins can suspend accounts.
- Agent tasks run inside the API request (bounded by time and tool-call limits). A dedicated Render Background Worker/queue is not included.
- Sandbox test execution is disabled by default; no tests are run on repository code.
- Rate limiting is per process (in-memory). For multiple API instances, use a shared store.
- Notification delivery is in-app only; email notifications are a stored preference.
- Embeddings/semantic search are not included; retrieval is lexical.

## License
See [LICENSE](LICENSE).
