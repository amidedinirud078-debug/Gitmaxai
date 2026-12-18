# API reference

Base path: /api/v1

## Authentication
- POST /auth/register — create a normal user (password 12–128 characters).
- POST /auth/login — issue a short-lived access token and set a Secure-in-production, HttpOnly, SameSite=Strict refresh cookie.
- POST /auth/refresh — rotate the refresh cookie; the old refresh token becomes unusable.
- POST /auth/logout — revoke the current session and clear the refresh cookie.
- POST /auth/logout-all — revoke every session for the current user.
- GET /auth/sessions — list active sessions owned by the current user.
- DELETE /auth/sessions/{session_id} — revoke one of the current user's sessions.
- GET /auth/me — authenticated profile; requires a live server-side session.

The refresh token is never returned in JSON and must not be stored in browser localStorage/sessionStorage. Browser clients should keep the access token in memory, send it in the Authorization header, and call refresh with credentials included. Cookie-backed auth requests must originate from an allowed CORS origin.

## Workspace and administration
- POST /projects — create an owned project.
- GET /projects — list only the caller's projects.
- DELETE /projects/{id} — delete only an owned project.
- POST /repositories/analyze — inspect metadata for a public GitHub repository.
- POST /chat — send prompt to configured compatible provider.
- GET /admin/users — Super Admin only.
- PATCH /admin/users/{user_id}/role — Super Admin only.
- GET /admin/overview — Super Admin only.

Interactive OpenAPI docs: /docs
