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

## Platform endpoints (added in v1.0)

### Models and chat workspace
- GET /models — server-configured allowed models, default model and provider status (no secrets).
- GET /conversations?q=&archived=&limit=&offset= — caller's conversations, newest first.
- POST /conversations — create a conversation `{title, model}`.
- GET /conversations/{id} — conversation with messages (owner only).
- PATCH /conversations/{id} — rename (`title`) and/or archive (`archived`).
- DELETE /conversations/{id} — delete conversation and messages.
- POST /chat — send a message `{message, conversation_id?, model?, project_id?, repository_submission_id?, stream?, regenerate?}`. With `stream=true` returns SSE events: `meta`, `delta`, `done`, `cancelled`, `error`. Messages and usage are persisted. `regenerate=true` replaces the last assistant answer.
- POST /conversations/{id}/cancel — request cancellation of active generation for the conversation.
- GET /usage?days=30 — caller's request/token/latency/error summary by model.

### Per-user GitHub App
- GET /integrations/github/connect — start installation; returns `authorization_url` and sets a short-lived state cookie.
- GET /integrations/github/callback — validate state, verify installation, store encrypted credential, sync repositories.
- GET /integrations/github/status — configured/connected/account/repository count.
- POST /integrations/github/sync — refresh authorized repositories from the installation.
- POST /integrations/github/disconnect — delete repository access, connection and encrypted credential.
- GET /github/repositories?q= — repositories authorized for the caller's installation.
- GET /github/repositories/{owner}/{repo}/branches
- GET /github/repositories/{owner}/{repo}/tree?branch=&path=
- GET /github/repositories/{owner}/{repo}/file?path=&ref= — blocked for secret/credential paths.
- GET /github/repositories/{owner}/{repo}/search?q=
- GET /github/repositories/{owner}/{repo}/pulls?state=open|closed|all
- GET /github/repositories/{owner}/{repo}/issues?state=open|closed|all
- POST /github/repositories/{owner}/{repo}/issues — requires `ENABLE_GITHUB_WRITE=true`.
- POST /github/webhooks — HMAC-SHA256 signature verification (`X-Hub-Signature-256`).

### Coding agent
- POST /agent/tasks — `{repository, branch, prompt, task_type: edit|inspect, model?}`. Runs planning, inspection, patch proposal, diff and sandbox adapter; never commits.
- GET /agent/tasks?status=&limit=&offset=
- GET /agent/tasks/{id} — task with events and file changes (diffs).
- POST /agent/tasks/{id}/cancel
- POST /agent/tasks/{id}/approve — `{approve: true|false, note?}`.
- POST /agent/tasks/{id}/commit — `{commit_message?, idempotency_key}`; requires approval, `ENABLE_GITHUB_WRITE=true`.
- POST /agent/tasks/{id}/pull-request — `{title?, body?, idempotency_key}`; requires a commit.

### Account, settings and notifications
- GET/PATCH /profile — display name.
- GET/PATCH /settings — `language` (en|bn), `theme`, `email_notifications`.
- GET /notifications?unread_only=&limit=, POST /notifications/{id}/read, POST /notifications/read-all
- GET /account/export — JSON export without credentials.
- POST /account/delete — `{password}`; deletes account data.
- POST /account/change-password — `{current_password, new_password}`; revokes all sessions.
- POST /api-keys, GET /api-keys, DELETE /api-keys/{id} — feature-flagged (`ENABLE_USER_API_KEYS`); plaintext returned once; use `X-API-Key` header. Scopes: `chat:read`, `chat:write`, `agent:read`.

### Admin (Super Admin only)
- GET /admin/overview — counts, 7-day usage, system status, flags.
- GET /admin/users, PATCH /admin/users/{id}/status — `{status: active|suspended}`.
- PATCH /admin/users/{id}/role — existing role control.
- GET /admin/usage?days=
- GET /admin/audit?limit=&action=
- GET /admin/agent-tasks?limit=
- GET /admin/providers — provider/model/secret presence booleans only.
- GET/PATCH /admin/flags — process-local feature flag overrides (durable values come from env vars).

### Health
- GET /health and GET /system/health — application, database, provider and GitHub configuration status without secrets.
