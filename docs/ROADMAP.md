# Implementation roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Repository inspection and architecture | Scaffolded |
| 2 | Project foundation | Complete — backend integration tests and frontend production build passed in GitHub Actions |
| 3 | Authentication and RBAC | Complete — session-bound access tokens, HttpOnly refresh-cookie rotation, session listing/revocation, logout-all, production secret/origin validation, browser auth client, Super Admin role controls and CI tests passed |
| 4 | Database and tenant isolation | Complete — Alembic migration/adoption, PostgreSQL async driver, transaction-local tenant context, PostgreSQL RLS for projects/repository submissions, least-privilege DB role and cross-tenant read/write tests passed in CI |
| 5 | GitHub integration | Complete — Super Admin-only OAuth with single-use state, encrypted primary token, verified GitHub account/scope, upstream token revocation, global public/private repository catalog and per-user public submission history; 14 backend tests and frontend production build passed in GitHub Actions. Live OAuth consent still requires deployment secrets and the Super Admin's GitHub approval |
| 6 | Repository intelligence | Complete — bounded GitHub metadata + streamed codeload ZIP scanner, actual commit tracking, language detection, generated/vendor/binary/sensitive-path filtering, common credential redaction, persistent file/chunk indexes, PostgreSQL RLS and owner-scoped lexical search APIs; 20 backend tests, PostgreSQL migration/RLS checks and frontend production build passed in CI. Embeddings, semantic/vector search, background workers and per-user private-repository consent remain future work |
| 7 | Global/user/session knowledge | Backend implemented; awaiting CI verification — global admin-published knowledge, user/project knowledge, tenant-scoped CRUD/search, PostgreSQL RLS, and chat context retrieval. Session-specific conversation memory remains in Phase 9. |
| 8 | AI routing | Implemented on phase-8-ai-routing branch: configurable provider registry, task-aware priority, local model support, retry/fallback and paid-provider opt-in gate; CI verification pending |
| 9 | Chat and memory | Basic provider chat endpoint; persistence/memory pending |
| 10 | Engineering agents | Agent planning interface only; execution pending |
| 11 | Execution sandbox | Disabled; isolated runner required |
| 12 | Tests and security | Initial unit tests; full suite pending |
| 13 | Admin dashboard | API overview only; UI pending |
| 14 | User dashboard | Initial responsive shell; project UI pending |
| 15 | Versioned API | Initial endpoints |
| 16 | Cloudflare deployment | Documentation/config example only |
| 17 | End-to-end testing | Pending |
| 18 | Production hardening | Pending |

Never mark a phase complete based only on files existing. Require tests, security review and deployment evidence appropriate to that phase.
