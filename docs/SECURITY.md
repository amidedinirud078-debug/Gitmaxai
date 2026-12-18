# Security model

- Passwords are hashed with Argon2 through pwdlib.
- Access tokens are short-lived signed JWTs bound to a server-side session ID. Every authenticated request checks that the session is active and not expired.
- Refresh tokens are high-entropy opaque values. Only SHA-256 hashes are stored; refresh tokens are delivered only through HttpOnly, SameSite=Strict cookies and are never returned in JSON. Production cookies use Secure.
- Refresh rotates the stored hash atomically; old tokens cannot be replayed. Logout revokes one session; logout-all revokes all sessions for the user; session listing/revocation is owner-scoped.
- Cookie-backed refresh/logout requests validate browser Origin against the configured CORS allowlist.
- Production configuration rejects the built-in development secret and requires a secret of at least 32 characters.
- Registration always creates role=user. Super Admin bootstrap is out-of-band; public registration cannot grant admin.
- Admin endpoints check the current database role, not the role claim in a token.
- Project queries filter by owner_id.
- GitHub inspection only accepts strict HTTPS github.com owner/repository paths and rejects private repositories.
- AI keys and primary GitHub tokens are server-side environment secrets only.
- No user repository code is executed by the web process.
- Remaining pre-production controls: HTTPS-only deployment, rate limits, email verification, account recovery, audit logging, CSP, dependency scanning, production database migrations and end-to-end browser tests.
