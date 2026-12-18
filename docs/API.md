# API reference (initial)

Base path: /api/v1

- GET /system/health — liveness response.
- POST /auth/register — create normal user (password 12–128 chars).
- POST /auth/login — issue short-lived bearer token.
- GET /auth/me — authenticated profile.
- POST /projects — create an owned project.
- GET /projects — list only the caller's projects.
- DELETE /projects/{id} — delete only an owned project.
- POST /repositories/analyze — inspect metadata for a public GitHub repository.
- POST /chat — send prompt to configured compatible provider.
- GET /admin/overview — Super Admin only.

Interactive OpenAPI docs: /docs
