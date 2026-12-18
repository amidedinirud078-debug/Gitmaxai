# OPBRAIN AI

Autonomous AI Software Engineering Platform — modular, security-first, free-tier-first.

> This repository is the implementation workspace. Features are marked experimental until their tests and deployment are verified. Never commit secrets.

## Current implementation status

- [x] Repository scaffold and architecture documentation
- [x] Next.js App Router frontend foundation
- [x] FastAPI backend foundation and health endpoint
- [x] SQLAlchemy models and migration baseline
- [x] Secure password hashing, signed session token foundation, role checks
- [x] Tenant-scoped project and repository APIs
- [x] GitHub public repository metadata/tree inspection (no private access by URL)
- [x] AI provider abstraction with optional OpenAI-compatible endpoint
- [x] Agent orchestration interfaces
- [x] Static security checks and test scaffolding
- [ ] Production OAuth, background workers, sandbox execution, pgvector RAG, full admin UI
- [ ] Live integration tests and production deployment

See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/SECURITY.md](docs/SECURITY.md).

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
- `infra/cloudflare/`: deployment configuration for supported frontend/edge workloads.
- `docs/`: architecture, security, operations and roadmap.
- `scripts/`: local validation helpers.

## Important security notes
- Configure a long random `APP_SECRET_KEY` before any non-local deployment.
- Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` only in a secure environment; never commit actual values.
- Normal users cannot connect the platform's primary GitHub account or promote global knowledge.
- Repository URLs are treated as untrusted input. Private repositories are never fetched using a URL alone.
- Arbitrary repository code is not executed by the API server. The execution sandbox remains disabled until a separately isolated runner is configured.

## License
See [LICENSE](LICENSE).
