# Render Deployment Guide

## 1. Services
Use the included `render.yaml` Blueprint or create manually:
- `opbrain-api` — Python web service, root directory `backend`
- `opbrain-web` — Node web service, root directory `frontend`
- `opbrain-db` — Render PostgreSQL (free plan available; paid recommended for production)
- Optional: external GPU/CPU inference server (vLLM, llama.cpp or a hosted OpenAI-compatible API)

Render Free web services sleep when idle and do not provide GPU, persistent local disk or guaranteed background processing. All durable state is in PostgreSQL. Do not expect SSE streams to start while a sleeping instance is cold-starting.

## 2. Build and start commands

### API (`backend/`)
- Build: `pip install -r requirements.txt`
- Pre-deploy: `alembic upgrade head` (if the plan does not support pre-deploy commands, run this as a one-off shell command before the first start and after every migration)
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers`
- Health check path: `/api/v1/health`

### Web (`frontend/`)
- Build: `npm install && npm run build`
- Start: `npm run start -- -H 0.0.0.0 -p $PORT`
- Health check path: `/`
- `NEXT_PUBLIC_API_BASE_URL` is baked at build time — set it before building.

## 3. Environment variables (API service)

Set these in Render Dashboard → Service → Environment. Never commit values.

Required:
- `APP_ENV=production`
- `APP_BASE_URL=https://<web-service>.onrender.com`
- `CORS_ORIGINS=https://<web-service>.onrender.com` (comma-separated allowlist, HTTPS only)
- `DATABASE_URL` — Render PostgreSQL internal connection string (from the `opbrain-db` database)
- `APP_SECRET_KEY` — long random secret (Render `generateValue` or manual)
- `ENCRYPTION_KEY` — Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

AI gateway:
- `AI_DEFAULT_PROVIDER=openai-compatible`
- `AI_GATEWAY_BASE_URL` — e.g. `https://api.openai.com/v1`, `https://<vllm-host>/v1`
- `AI_GATEWAY_API_KEY`
- `AI_DEFAULT_MODEL`
- `AI_MODELS` — optional comma-separated allowlist `model-id:Label,model2:Label2`

GitHub App (per-user, least privilege):
- `GITHUB_APP_ID`
- `GITHUB_APP_SLUG`
- `GITHUB_PRIVATE_KEY` (PEM; `\n` accepted)
- `GITHUB_WEBHOOK_SECRET`

Optional legacy Super Admin OAuth (global catalog):
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`, `GITHUB_TOKEN_ENCRYPTION_KEY`, `GITHUB_EXPECTED_LOGIN`

Feature flags and limits:
- `ENABLE_GITHUB_WRITE=true` (set `false` to disable issue/commit/PR writes)
- `ENABLE_AGENT_EXECUTION=true` (set `false` to disable agent tasks)
- `ENABLE_USER_API_KEYS=false`
- `MAX_AGENT_TASK_SECONDS=120`, `MAX_AGENT_TOOL_CALLS=25`
- `MAX_UPLOAD_BYTES=1048576`, `RATE_LIMIT_PER_MINUTE=60`, `LOGIN_RATE_LIMIT_PER_MINUTE=10`

Observability:
- `LOG_LEVEL=INFO`, `LOG_REDACTION_ENABLED=true`

Frontend service:
- `NEXT_PUBLIC_API_BASE_URL=https://<api-service>.onrender.com` (not a secret)

## 4. Database migrations and RLS role
- Migrations `0001`–`0005` are additive. `0005_platform_core` adds chat, GitHub, agent, usage, audit, API key, settings and notification tables.
- Render database URLs start with `postgres://`; the app converts them to `postgresql+asyncpg://` automatically.
- For least privilege, create a non-superuser role without `BYPASSRLS` for runtime traffic, and run migrations with the owner role. If you use the Render-provided user directly, remember it may bypass RLS — application-level owner filters are always enforced in addition to RLS.

## 5. GitHub App setup (summary)
See [GITHUB_APP_SETUP.md](GITHUB_APP_SETUP.md).
- Callback URL: `https://<api-service>.onrender.com/api/v1/integrations/github/callback`
- Webhook URL: `https://<api-service>.onrender.com/api/v1/github/webhooks`
- Permissions: Metadata read; Contents read/write; Pull requests read/write; Issues read/write (only if issue feature used). No Actions, Administration, Secrets or organization permissions.
- Install only on selected repositories.

## 6. Deployment flow
1. Connect the GitHub repository to Render.
2. Apply `render.yaml` or create services with the commands above.
3. Set all environment variables; save `ENCRYPTION_KEY` in a password manager.
4. Deploy the API and confirm `alembic upgrade head` succeeded.
5. Bootstrap the first Super Admin with `scripts/bootstrap_admin.py` using temporary environment variables or a one-off shell.
6. Deploy the frontend with `NEXT_PUBLIC_API_BASE_URL` set.
7. Verify `/api/v1/health`, signup/login, chat streaming, GitHub connect, read-only browse, and a test-repository commit/PR flow.
8. Check logs: no tokens, keys or prompts should appear.

## 7. Rollback
- Keep the previous deploy available in Render and roll back via the dashboard.
- Migrations are additive; use a verified PostgreSQL backup before any destructive change.
- To quickly disable high-impact features without redeploying the frontend, set `ENABLE_GITHUB_WRITE=false` and/or `ENABLE_AGENT_EXECUTION=false` and restart the API service.

## 8. Inference deployment (optional self-hosting)
Run vLLM or llama.cpp on a compatible GPU/CPU host, not on the standard Render web service. Expose an authenticated HTTPS OpenAI-compatible endpoint, restrict inbound network access, set `AI_GATEWAY_BASE_URL` and `AI_GATEWAY_API_KEY`, and keep `AI_ALLOW_PRIVATE_ENDPOINTS=false` in production (only enable it for a trusted private inference host in development).
