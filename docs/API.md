# API reference (initial)

Base path: /api/v1

- GET /system/health — liveness response.
- POST /auth/register — create normal user (password 12–128 chars).
- POST /auth/login — issue short-lived access token and opaque refresh token.
- POST /auth/refresh — rotate a one-time refresh token and issue a new access token.
- POST /auth/logout — revoke the current session immediately.
- GET /auth/me — authenticated profile; requires a live server-side session.
- POST /projects — create an owned project.
- GET /projects — list only the caller's projects.
- DELETE /projects/{id} — delete only an owned project.
- POST /repositories/analyze — inspect metadata for a public GitHub repository.
- POST /chat — send prompt to configured compatible provider.
- GET /admin/overview — Super Admin only.

Refresh tokens are returned once at login/refresh. Store them securely; never log or expose them. A refresh token is single-use and is invalid after rotation, expiry, or logout.

Interactive OpenAPI docs: /docs
