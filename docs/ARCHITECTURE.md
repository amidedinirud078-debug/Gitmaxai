# Architecture

## System boundaries
- Next.js frontend: presentation and browser-side API calls.
- FastAPI: identity, authorization, projects, repository metadata, AI-provider gateway and orchestration APIs.
- SQL database: users, sessions, projects and repository submissions. SQLite is for local development; PostgreSQL is the target relational database.
- Alembic: explicit, versioned schema changes. The API does not run create_all() at startup.
- PostgreSQL Row-Level Security: tenant policies protect projects and repository submissions using a transaction-local tenant identity set only after access-token and server-side session validation.
- AI provider: OpenAI-compatible endpoint configured only on the server.
- GitHub inspector: public metadata lookup only; URL validation and private-repository rejection are mandatory.

## Tenant boundaries
1. User identity is global; normal users are created with role=user.
2. Every project and repository submission carries a non-null owner_id referencing users.id.
3. Application queries filter by the authenticated owner ID.
4. PostgreSQL RLS applies to projects and repository_submissions with both USING and WITH CHECK policies. Missing tenant context denies access.
5. The API sets app.current_user_id transaction-locally only after validating the signed access token and matching live AuthSession row. The context resets at transaction end.
6. AuthSession records remain protected by authenticated application queries and explicit user_id filters; global admin endpoints do not expose session records.
7. Global knowledge and primary GitHub credentials are Super Admin-only.
8. Arbitrary source code is never executed in the API process.

## Database migrations
- Apply schema changes from backend/ with alembic upgrade head.
- The initial migration detects and adopts existing prototype tables created by the earlier SQLAlchemy create_all() setup, and adds missing indexes without recreating existing tables.
- Production API startup never creates or alters schema.
- PostgreSQL RLS is enabled only on PostgreSQL; SQLite remains useful for local unit/integration tests.
- The CI pipeline runs migrations against PostgreSQL and exercises RLS using a separate non-superuser application role.

## Planned extensions
PostgreSQL full schema evolution, encrypted GitHub credentials, repository indexing, pgvector retrieval, admin approval workflow, audit events, isolated runner, OAuth app integration and deployment automation require separate implementation and verification.
