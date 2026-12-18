# Cloudflare frontend deployment

## Frontend: Cloudflare Pages (static export)

The current Next.js App Router frontend is configured with `output: "export"`.
It can be built as a static site without changing the FastAPI or PostgreSQL backend.

Cloudflare Pages Git build settings:

- Repository: `amidedinirud078-debug/Gitmaxai`
- Root directory: `frontend`
- Build command: `npm run build`
- Build output directory: `out`
- Production branch: `phase-8-ai-routing` for the initial preview only

Set `NEXT_PUBLIC_API_BASE_URL` to the public HTTPS URL of the separately deployed FastAPI backend when that service is ready. Until then, the frontend intentionally shows that the API connection is pending and does not fall back to localhost.

## Backend and data

Keep FastAPI, SQLAlchemy, PostgreSQL, migrations, authentication, tenant isolation, and GitHub token encryption unchanged. Do not move the database to D1.

The existing backend uses async SQLAlchemy/asyncpg and Python dependencies that need a separate compatibility review before selecting Cloudflare compute. Hyperdrive can connect Workers to PostgreSQL, but it does not make an unsupported Python runtime or database driver compatible by itself.

## Deployment safety

- Do not store credentials in Git.
- Do not deploy the production branch until the deployment preview and API integration are tested.
- The initial Pages deployment is a preview from the development branch; merge to `main` only after review and explicit approval.
