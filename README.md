# OPBRAIN AI

Autonomous AI Software Engineering Platform — modular, security-first, free-tier-first.

> This repository is the implementation workspace. Features are marked experimental until their tests and deployment are verified. Never commit secrets.

## Current implementation status

- [x] Initial repository scaffold and architecture documentation
- [x] Next.js App Router frontend foundation and API health check UI
- [x] FastAPI API foundation and health endpoint
- [x] SQLAlchemy models for users, sessions, projects and repository submissions
- [x] Argon2 password hashing, session-bound JWTs, rotating HttpOnly refresh cookies and logout/revocation
- [x] Super Admin role management with privilege-boundary checks
- [x] User-owned project routes with application owner filtering
- [x] Alembic migration foundation and async PostgreSQL driver
- [x] PostgreSQL RLS policies for projects and repository submissions
- [x] Transaction-local tenant context installed after session validation
- [x] Public GitHub repository metadata inspector with strict canonical URL validation; private URL access rejected
- [x] Super Admin-only GitHub OAuth flow with single-use state, encrypted primary token storage and GitHub grant revocation (CI-verified)
- [x] Super Admin global repository catalog for public/private repositories, with upstream token revocation on disconnect
- [x] Per-user public repository submissions and owner-scoped submission history
- [x] Bounded public source scanner, language detection, chunked source indexing and owner-scoped lexical code search
- [x] PostgreSQL RLS for repository index, file and chunk data; common secret redaction and generated/binary file filtering
- [x] Optional server-side OpenAI-compatible provider adapter
- [x] Agent planning interface (does not execute generated code)
- [x] Backend integration tests and frontend production build in GitHub Actions
- [x] Phase 4 PostgreSQL migration, legacy-schema adoption and RLS verification (additional domain tables are added with their later feature phases)
- [ ] Configure real GitHub OAuth App credentials and complete Super Admin consent in the deployment environment
- [x] Phase 6 source indexing and lexical search; 20 backend tests, PostgreSQL RLS/migration checks and frontend production build passed in CI
- [x] Phase 7 knowledge foundation: Super Admin global publishing, private user/project knowledge, lexical retrieval, PostgreSQL RLS and chat context integration (CI verification pending)
- [ ] Embeddings, semantic search, background indexing workers and per-user private-repository OAuth
- [x] Phase 8 provider routing foundation: free-first provider registry, task-aware ordering, OpenAI-compatible local/API adapters, bounded retries, automatic fallback and paid-provider opt-in gate (CI verification pending)
- [ ] Background workers, sandbox execution, pgvector RAG and full admin UI

See [docs/ROADMAP.md](docs/ROADMAP.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/ADMIN_BOOTSTRAP.md](docs/ADMIN_BOOTSTRAP.md), and [docs/GITHUB_OAUTH_SETUP.md](docs/GITHUB_OAUTH_SETUP.md) and [docs/REPOSITORY_INDEXING.md](docs/REPOSITORY_INDEXING.md).

## Quick start

### Backend
```bash
cd backend
python -m venv .venv
# Activate the virtual environment, then:
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload
```
API health: http://127.0.0.1:8000/api/v1/system/health

SQLite is used by default for local development. For PostgreSQL, configure DATABASE_URL with a postgresql+asyncpg URL and apply migrations before starting the API. The API no longer creates or changes database tables at startup.

### Frontend
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

The frontend expects the API at NEXT_PUBLIC_API_BASE_URL (default http://127.0.0.1:8000).

## Architecture
- `frontend/`: Next.js + TypeScript + Tailwind user interface.
- `backend/`: FastAPI modular API, auth, tenant-aware data access, AI and agent services.
- `backend/migrations/`: versioned Alembic schema migrations.
- `infra/cloudflare/`: deployment configuration guidance for supported frontend/edge workloads.
- `docs/`: architecture, security, operations and roadmap.
- `scripts/`: local validation helpers.

## Important security notes
- Configure a long random APP_SECRET_KEY before any non-local deployment.
- Bootstrap the first administrator out-of-band using the documented script and private environment variables, after applying migrations.
- Use a dedicated non-superuser PostgreSQL runtime role without BYPASSRLS; never run the public API as the migration owner or database superuser.
- Only Super Admins can connect the platform primary GitHub account or manage the global repository catalog; normal users have isolated public-repository submissions.
- Repository URLs are untrusted input. Private repositories are never fetched using a URL alone.
- Arbitrary repository code is not executed by the API server. The execution sandbox remains disabled until a separately isolated runner is configured.

## License
See [LICENSE](LICENSE).

## Authentication foundation
Phase 3 authentication and RBAC are implemented and CI-verified. See `docs/API.md` and `docs/SECURITY.md`.
