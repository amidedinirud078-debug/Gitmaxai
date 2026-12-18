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

## User workspace
- POST /projects — create an owned project.
- GET /projects — list only the caller's projects.
- DELETE /projects/{id} — delete only an owned project.
- POST /repositories/analyze — inspect and save metadata for a public GitHub repository only.
- GET /repositories — list only the caller's own repository submissions.
- POST /repositories/{submission_id}/index — scan and index supported text files from an owned public repository submission.
- GET /repositories/{submission_id}/index — retrieve the caller's own index metadata and indexed file list.
- GET /repositories/{submission_id}/search?q=term — lexical keyword search across the caller's own indexed source chunks (up to 20 matches).
- POST /knowledge — create a private user knowledge document, or project knowledge when project_id is supplied.
- GET /knowledge — list global knowledge plus the caller's private knowledge; optional project_id includes that owned project's knowledge.
- GET /knowledge/{document_id} — retrieve a visible document's content.
- GET /knowledge/search?q=term — lexical search over visible knowledge chunks.
- PATCH /knowledge/{document_id} and DELETE /knowledge/{document_id} — change only caller-owned user/project knowledge.
- POST /admin/knowledge — Super Admin-only global knowledge publishing.
- PATCH /admin/knowledge/{document_id} and DELETE /admin/knowledge/{document_id} — Super Admin-only global knowledge management.
- POST /chat — send a prompt to the configured compatible provider; optional project_id and repository_submission_id add authorized retrieved context.

Normal users cannot use the platform's primary GitHub credential, access the Super Admin global repository catalog, or fetch private repositories by URL alone. A public repository submission and its index/files/chunks are scoped to the user who submitted it. Indexing is bounded and synchronous in this phase; it does not execute repository code or generate embeddings.

## Super Admin GitHub integration
- GET /admin/github/connect — begin GitHub OAuth; returns an authorization URL and sets a short-lived HttpOnly state cookie.
- GET /admin/github/callback — validate the single-use OAuth state, exchange the code, verify the GitHub account and store the encrypted token.
- GET /admin/github/connection — return connection status, GitHub login and scopes; never returns the token.
- DELETE /admin/github/connection — revoke the upstream OAuth grant and delete the primary credential.
- GET /admin/github/repositories — list the global repository catalog.
- POST /admin/github/repositories — add a repository visible to the connected GitHub account, including private repositories.
- DELETE /admin/github/repositories/{id} — remove a repository from the global catalog.

All /admin/github endpoints are Super Admin-only except the OAuth callback, which requires a matching short-lived state cookie and unconsumed database state created by an authenticated Super Admin initiation. The primary GitHub token is encrypted at rest and is never returned by an API response.

## Administration
- GET /admin/users — Super Admin only.
- PATCH /admin/users/{user_id}/role — Super Admin only.
- GET /admin/overview — Super Admin only.

Interactive OpenAPI docs: /docs
