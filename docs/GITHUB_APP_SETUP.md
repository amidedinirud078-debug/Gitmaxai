# Per-user GitHub App setup

OPBRAIN uses a GitHub App so each user grants access only to the repositories they select. Tokens are short-lived installation tokens created server-side; the browser never receives them.

## 1. Create the GitHub App
In GitHub: **Settings → Developer settings → GitHub Apps → New GitHub App**.

- **Homepage URL:** your frontend URL
- **Callback URL:** `https://<api-host>/api/v1/integrations/github/callback`
- **Webhook URL (optional but recommended):** `https://<api-host>/api/v1/github/webhooks`
- **Webhook secret:** a long random value (set the same value as `GITHUB_WEBHOOK_SECRET`)
- **Repository permissions (least privilege):**
  - Metadata: Read-only (required)
  - Contents: Read and write (write is needed only for approved commits)
  - Pull requests: Read and write (needed only for PR creation)
  - Issues: Read and write (only if you use the issue feature)
  - Leave Actions, Administration, Secrets, Checks, Deployments and organization permissions disabled
- **Where can this app be installed:** Any account or the intended organization, then install on **selected repositories only**.

## 2. Configure Render environment variables (API service)
Set in Render Dashboard → Environment (never commit):
- `GITHUB_APP_ID`
- `GITHUB_APP_SLUG` (the URL slug, e.g. `opbrain-ai`)
- `GITHUB_PRIVATE_KEY` (PEM private key; `\n` escapes are accepted)
- `GITHUB_WEBHOOK_SECRET`
- `ENCRYPTION_KEY` (Fernet key used to encrypt stored credential values)

Without these, `GET /api/v1/integrations/github/connect` returns 503 and the UI shows "not configured".

## 3. User flow
1. User opens **Repositories → Connect GitHub**.
2. API `GET /api/v1/integrations/github/connect` creates a single-use state (10 min expiry, bound to an HttpOnly cookie) and returns the GitHub App install URL.
3. User installs the App on selected repositories.
4. GitHub redirects to the callback. The API validates state/cookie, verifies the installation through the App JWT, stores the encrypted credential, and syncs the authorized repository list.
5. User returns to the app and presses **I finished installing** (calls `POST /api/v1/integrations/github/sync`).
6. **Disconnect** deletes the repository access rows, connection and encrypted credential. Uninstalling the App itself is done in GitHub settings.

## 4. Webhooks
`POST /api/v1/github/webhooks` verifies `X-Hub-Signature-256` with HMAC-SHA256 using `GITHUB_WEBHOOK_SECRET`. Invalid or missing signatures return 401. `installation.deleted` / `installation.suspend` remove the local connection and repository list.

## 5. Write safety
- Issues/commit/PR endpoints require `ENABLE_GITHUB_WRITE=true`.
- Commit and pull request require an explicit `POST /agent/tasks/{id}/approve` first, then `commit` / `pull-request` with an idempotency key.
- The agent only modifies files it inspected in the selected repository/branch; deletes and workflow changes are disabled.
- Secret/credential paths (`.env`, keys, `secrets/`, etc.) are blocked before any GitHub request.

## 6. Legacy Super Admin OAuth App (optional)
The existing `/api/v1/admin/github/*` OAuth flow and global repository catalog are kept for Super Admin-only use. Its setup is described in [GITHUB_OAUTH_SETUP.md](GITHUB_OAUTH_SETUP.md). It is separate from per-user GitHub App access.
