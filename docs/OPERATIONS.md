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
