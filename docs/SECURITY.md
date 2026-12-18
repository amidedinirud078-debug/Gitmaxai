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
- AuthSession access is owner-scoped in application queries; no session listing API accepts arbitrary user IDs.
- GitHub inspection only accepts strict HTTPS github.com owner/repository paths and rejects private repositories.
- AI keys and primary GitHub tokens are server-side environment secrets only.
- No user repository code is executed by the web process.
- Remaining pre-production controls: HTTPS-only deployment, rate limits, email verification, account recovery, audit logging, CSP, dependency scanning, full production migrations and end-to-end browser tests.
