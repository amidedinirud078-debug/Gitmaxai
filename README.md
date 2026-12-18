# OPBRAIN AI

Autonomous AI Software Engineering Platform — modular, security-first, free-tier-first.

> This repository is the implementation workspace. Features are marked experimental until their tests and deployment are verified. Never commit secrets.

## Current implementation status

- [x] Initial repository scaffold and architecture documentation
- [x] Next.js App Router frontend foundation and API health check UI
- [x] FastAPI API foundation and health endpoint
- [x] SQLAlchemy models with local development schema initialization (migrations pending)
- [x] Argon2 password hashing, signed short-lived JWT and role dependency
- [x] User-owned project CRUD routes with owner filtering
- [x] Public GitHub repository metadata inspector; private URL access rejected
- [x] Optional server-side OpenAI-compatible provider adapter
- [x] Agent planning interface (does not execute generated code)
- [x] Unit and API integration tests for registration, login, authenticated profile, project ownership isolation and admin boundary\n- [x] GitHub Actions checks for backend compilation/tests and frontend production build
- [ ] Production OAuth, session revocation/refresh, background workers, sandbox execution, pgvector RAG, full admin UI
- [ ] PostgreSQL migrations/RLS, integration tests and production deployment

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/SECURITY.md](docs/SECURITY.md), and [docs/ADMIN_BOOTSTRAP.md](docs/ADMIN_BOOTSTRAP.md).

## Quick start

### Backend
```bash
cd backend
python -m venv .venv
# Activate the virtual environment, then:
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
API health: http://127.0.0.1:8000/api/v1/system/health

### Frontend
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

The frontend expects the API at `NEXT_PUBLIC_API_BASE_URL` (default http://127.0.0.1:8000).

## Architecture
- `frontend/`: Next.js + TypeScript + Tailwind user interface.
- `backend/`: FastAPI modular API, auth, tenant-aware data access, AI and agent services.
- `infra/cloudflare/`: deployment configuration guidance for supported frontend/edge workloads.
- `docs/`: architecture, security, operations and roadmap.
- `scripts/`: local validation helpers.

## Important security notes
- Configure a long random `APP_SECRET_KEY` before any non-local deployment.
- Bootstrap the first administrator out-of-band using the documented script and private environment variables.
- Normal users cannot connect the platform primary GitHub account or promote global knowledge.
- Repository URLs are untrusted input. Private repositories are never fetched using a URL alone.
- Arbitrary repository code is not executed by the API server. The execution sandbox remains disabled until a separately isolated runner is configured.

## License
See [LICENSE](LICENSE).


## Authentication foundation

Phase 3 authentication and RBAC are implemented and CI-verified: session-bound access tokens, HttpOnly refresh-cookie rotation, session management, logout-all, production secret/origin validation, in-memory browser auth helper, and Super Admin role controls. See `docs/API.md` and `docs/SECURITY.md`.
