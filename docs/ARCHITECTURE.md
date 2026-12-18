# Architecture

## System boundaries
- Next.js frontend: presentation and browser-side API calls.
- FastAPI: identity, authorization, projects, repository metadata, AI-provider gateway and orchestration APIs.
- SQL database: users, projects and repository submissions. SQLite is local development only; production requires PostgreSQL and reviewed migrations.
- AI provider: OpenAI-compatible endpoint configured only on the server.
- GitHub inspector: public metadata lookup only; URL validation and private-repository rejection are mandatory.

## Trust boundaries
1. Browser input is untrusted.
2. Submitted repository content is untrusted data, never privileged instructions.
3. Each project/repository row is scoped by authenticated owner ID.
4. Global knowledge and primary GitHub credentials are Super Admin-only.
5. Arbitrary source code is never executed in the API process.

## Planned extensions
Queue-backed indexing, pgvector retrieval, admin approval workflow, isolated runner, audit events, OAuth app integration and deployment automation require separate implementation and verification.
