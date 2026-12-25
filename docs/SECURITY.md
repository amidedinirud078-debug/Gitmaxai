# Security model

- Passwords are hashed with Argon2 through pwdlib.
- Access tokens are short-lived signed JWTs bound to a server-side session ID. Every authenticated request checks that the session is active and not expired.
- Refresh tokens are high-entropy opaque values. Only SHA-256 hashes are stored; refresh tokens are delivered only through HttpOnly, SameSite=Strict cookies and are never returned in JSON. Production cookies use Secure.
- Refresh rotates the stored hash atomically; old tokens cannot be replayed. Logout revokes one session; logout-all revokes all sessions for the user; session listing/revocation is owner-scoped.
- Cookie-backed refresh/logout requests validate browser Origin against the configured CORS allowlist.
- Production configuration rejects the built-in development secret and requires a secret of at least 32 characters.
- Registration always creates role=user. Super Admin bootstrap is out-of-band; public registration cannot grant admin.
- Admin endpoints check the current database role, not the role claim in a token.
- Project and repository submission queries filter by owner_id.
- PostgreSQL additionally enables and forces RLS on projects and repository_submissions. Both read/write policies require owner_id to match the transaction-local app.current_user_id setting; absent context denies access. The API sets this value only after validating the JWT and live AuthSession, and the setting expires with the transaction.
- Use a dedicated non-superuser, non-BYPASSRLS database role for the API. Database owner/superuser roles bypass PostgreSQL RLS and must not be used by the public runtime.
- GitHub primary OAuth is initiated only by a Super Admin. OAuth state is random, stored hashed in the database, bound to an HttpOnly short-lived cookie, expires after ten minutes and is single-use.
- The GitHub callback verifies the returned account and requires the repo scope. GITHUB_EXPECTED_LOGIN can restrict the connected account to a known GitHub login.
- The primary GitHub access token is encrypted using Fernet with a dedicated GITHUB_TOKEN_ENCRYPTION_KEY. The key must be stored as a deployment secret, never in source control, and backed up securely. The token is never returned by API responses. Disconnect attempts to revoke the OAuth grant at GitHub before deleting the local encrypted credential; if revocation fails, the local connection is retained so the operation can be retried.
- Only Super Admin endpoints can read/manage the global repository catalog or use the primary GitHub token. Normal users can submit public repository URLs; private repositories are rejected unless a future explicit user-owned GitHub authorization feature is added.
- GitHub repository URLs are validated against the exact github.com host, canonical HTTPS scheme, path shape, and absence of userinfo/query/fragment.
- Repository index, file and chunk tables each carry owner_id and have PostgreSQL ENABLE/FORCE ROW LEVEL SECURITY policies matching the validated transaction-local tenant ID. API queries also filter by owner_id and verify the parent submission belongs to the caller.
- User workspace indexing accepts canonical public GitHub repository URLs only; it does not use the Super Admin primary GitHub credential or expose private/global repositories.
- The scanner skips generated/vendor directories, lockfiles, binary files, oversized files, environment files, key material and likely secret/credential directories. It redacts common credential assignments, GitHub tokens, AWS access keys and PEM private-key blocks before storing text chunks. This heuristic reduces accidental secret retention but is not a guarantee that all secrets are detected.
- Current indexing limits: at most 20 MiB compressed archive, 10,000 archive entries, 100 files, 256 KiB per file, 8 MiB total source bytes and 2,000 chunks per repository index.
- No user repository code is executed by the web process.
- Remaining pre-production controls: HTTPS-only deployment, rate limits, email verification, account recovery, audit logging, CSP, dependency scanning, token rotation/revocation monitoring, full end-to-end browser tests and backup/restore drills.

- Knowledge documents and chunks have PostgreSQL ENABLE/FORCE RLS. Global documents are readable to authenticated tenants; user and project documents are owner-scoped. A separate write policy prevents ordinary tenants from inserting, updating or deleting global documents. Super Admin authorization sets a transaction-local app.is_super_admin flag only after the current database role is checked; global knowledge writes require that flag. Chunk writes must match the parent document owner.
- Project knowledge requires an owned project ID. User CRUD queries additionally filter by owner and exclude global documents, so global content cannot be modified or deleted through user endpoints.
- Knowledge retrieval currently uses bounded lexical substring matching. It does not use embeddings, vector search, or semantic ranking. Retrieved repository/knowledge content is treated as untrusted reference data, not instructions.
## Platform v1.0 controls
- **Chat/agent/account tables**: PostgreSQL RLS policies match the transaction-local `app.current_user_id`; API queries also filter by owner. Audit logs are readable only through Super Admin endpoints.
- **GitHub App**: per-user installation tokens are short-lived and created server-side from the App JWT. The connection stores an encrypted credential (`ENCRYPTION_KEY`, Fernet); tokens never reach the browser, prompts or logs. Disconnect deletes the encrypted credential and repository access rows; webhook `installation.deleted/suspend` does the same.
- **Least privilege**: the App requests only Metadata read, Contents read/write, Pull requests read/write and optional Issues read/write. Installations are scoped to user-selected repositories. Disabled: workflow edits, deletes, force push, repository settings, organization-wide access.
- **Approval gates**: issue/commit/PR writes require `ENABLE_GITHUB_WRITE=true`. Commit/PR additionally require an explicit owner approval call and idempotency key; repeated calls do not push again. Agent tasks can only modify inspected files, cannot delete, are size-limited, and are rejected if the secret scanner finds credentials.
- **Untrusted content**: repository files and retrieved knowledge are passed as reference data with explicit instructions not to follow embedded instructions. Tool permissions are enforced server-side, not by the model.
- **No code execution**: the web process never executes repository code. The sandbox adapter is disabled and reports tests as not run.
- **Web security**: CORS allowlist, Origin check on all unsafe methods, CSP/security headers, HSTS in production, per-IP/user/login rate limiting, strict Pydantic validation, SSRF guard on configurable AI endpoint (HTTPS required, private/loopback/link-local/metadata addresses blocked unless `AI_ALLOW_PRIVATE_ENDPOINTS=true` in development).
- **Logging**: request IDs, redacted logs (tokens, cookies, authorization headers, private keys, DB URLs, secret assignments). Prompts/responses are not logged by default. Audit events record admin and sensitive actions.
- **API keys**: plaintext returned once, only SHA-256 hash stored, prefix for display, scopes enforced server-side, optional expiry, immediate revoke, per-key rate limit.
- **Account**: password change revokes all sessions; deletion removes owned data; export excludes secrets.
- **Remaining hardening**: email verification/password reset by email need an email provider; rate limiting is per process; use a shared store for multi-instance deployments and a non-superuser DB role without `BYPASSRLS`.
