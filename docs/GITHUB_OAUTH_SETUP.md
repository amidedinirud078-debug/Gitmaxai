# Super Admin GitHub OAuth setup

This integration is deliberately separate from normal user accounts. Only a signed-in Super Admin can start the platform's primary GitHub OAuth connection. Normal users cannot read or use this token or see the global repository catalog.

## 1. Create a GitHub OAuth App

In GitHub, open **Settings → Developer settings → OAuth Apps → New OAuth App**.

Set:
- **Application name:** OPBRAIN AI
- **Homepage URL:** the public OPBRAIN frontend URL
- **Authorization callback URL:** the exact public API callback URL, for example `https://YOUR_API_HOST/api/v1/admin/github/callback`

Save the OAuth App. Copy its Client ID and generate/copy a Client Secret. Never put the Client Secret in frontend code or commit it to Git.

## 2. Configure backend secrets

Set these variables in the backend deployment's secret/environment settings:

- `GITHUB_CLIENT_ID`: OAuth App Client ID
- `GITHUB_CLIENT_SECRET`: OAuth App Client Secret
- `GITHUB_REDIRECT_URI`: exact callback URL configured in the OAuth App
- `GITHUB_TOKEN_ENCRYPTION_KEY`: generate using `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
- `GITHUB_EXPECTED_LOGIN`: optional expected GitHub login, recommended for restricting the integration to the intended account

Keep the Fernet key stable and back it up in a secure password manager or secret manager. If the key is lost, the encrypted GitHub token cannot be decrypted. If the key is compromised, rotate the GitHub OAuth grant and encryption key.

Production callback URLs must use HTTPS. Do not use the development HTTP callback in production.

## 3. Apply database migration

From the backend directory run:

```sh
alembic upgrade head
```

The migration adds the primary GitHub connection record, one-time OAuth state records and the Super Admin global repository catalog.

## 4. Connect as Super Admin

1. Sign in to OPBRAIN as a Super Admin.
2. Call `GET /api/v1/admin/github/connect` with the Super Admin access token.
3. Open the returned `authorization_url` in the same browser session. The API sets a short-lived HttpOnly state cookie.
4. Approve the requested `repo read:user` scope on GitHub.
5. GitHub returns the browser to the configured callback. The API checks the state cookie and single-use database state, verifies the GitHub account, and encrypts the token before saving it.
6. Check `GET /api/v1/admin/github/connection`. It returns connection status, GitHub login and scopes, never the token.

The callback is not a general login endpoint. It only completes a recent OAuth flow initiated by a Super Admin; the initiating account must still have the Super Admin role.

## 5. Add global repositories

Use `POST /api/v1/admin/github/repositories` with JSON:

```json
{"full_name":"OWNER/REPOSITORY"}
```

The backend uses the encrypted primary token to verify that the repository is visible to the connected GitHub account, then adds its metadata to the global catalog. Private repositories may be added by the Super Admin, but normal users cannot access the catalog or use the primary token.

To disconnect, call `DELETE /api/v1/admin/github/connection`. The backend first asks GitHub to revoke the OAuth grant, then deletes the local encrypted credential. If GitHub revocation fails, the local connection is retained so the operation can be retried.

## User repository boundary

Normal users can submit public GitHub repository URLs through `POST /api/v1/repositories/analyze` and list only their own submissions through `GET /api/v1/repositories`. A private repository URL alone never grants access. A separate user-owned GitHub authorization flow would require its own design and consent; it is not part of the platform primary connection.
