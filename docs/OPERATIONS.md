# Operations

## Local development
Use Python 3.11+ and Node.js 20+. Copy backend/.env.example to backend/.env and frontend/.env.example to frontend/.env.local. Replace the development secret with a random value.

## Database migrations
From the backend directory, after installing requirements:
```sh
alembic upgrade head
alembic current
```
SQLite is the default local database. The migration also adopts the earlier prototype tables if they already exist. This baseline intentionally refuses automatic downgrade because it may have adopted existing user data; use a verified backup and a reviewed forward migration for schema rollback.

## PostgreSQL
Set DATABASE_URL to an async PostgreSQL URL, for example:
```sh
DATABASE_URL=postgresql+asyncpg://opbrain_user:YOUR_PASSWORD@HOST:5432/opbrain
```
Apply alembic upgrade head before starting the API. The runtime database role should be a non-superuser without BYPASSRLS, with only the required table and sequence privileges. Do not use the migration owner/superuser as the public API runtime role.

## Start backend
```sh
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

## Start frontend
```sh
cd frontend
npm install
npm run dev
```

## Tests
```sh
cd backend
pytest
```
The PostgreSQL RLS integration test runs when OPBRAIN_TEST_POSTGRES_URL points to a migrated database using a non-superuser application role. GitHub Actions provisions this database automatically.

These commands are instructions; run them in a real environment and record output before claiming they pass.

## Production (Render)
See [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) for services, commands and environment variables. Short version:
- API: `pip install -r requirements.txt`; pre-deploy `alembic upgrade head`; start `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers`; health `/api/v1/health`.
- Web: `npm install && npm run build`; start `npm run start -- -H 0.0.0.0 -p $PORT`; set `NEXT_PUBLIC_API_BASE_URL` at build time.
- Secrets live only in Render Environment Variables. `.env` is gitignored.

## Feature flags and rollback
Set `ENABLE_GITHUB_WRITE=false` to disable issue/commit/PR writes and `ENABLE_AGENT_EXECUTION=false` to disable agent tasks, then restart the API. Admins can also toggle flags for the running process from the Admin page (resets on restart).

## Retention and cleanup
- `agent_workspaces.expires_at` defaults to 7 days after task creation; run a periodic cleanup job (or SQL) to remove expired workspaces if required by your policy.
- Audit logs, usage events and chats are kept until the user deletes them or the account is deleted. Define a retention window for your deployment.

## Backups
Enable Render PostgreSQL backups on a paid plan, or schedule `pg_dump` to external storage. Test restore procedures before production use.

## Bootstrap first Super Admin
```sh
BOOTSTRAP_ADMIN_EMAIL=admin@example.com BOOTSTRAP_ADMIN_PASSWORD='at-least-16-characters' python scripts/bootstrap_admin.py
```
Run once after `alembic upgrade head`. Do not store these values in the repository.
