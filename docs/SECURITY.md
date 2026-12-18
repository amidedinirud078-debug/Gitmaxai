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
- No user repository code is executed by the web process.
- Remaining pre-production controls: HTTPS-only deployment, rate limits, email verification, account recovery, audit logging, CSP, dependency scanning, token rotation/revocation monitoring, full end-to-end browser tests and backup/restore drills.
