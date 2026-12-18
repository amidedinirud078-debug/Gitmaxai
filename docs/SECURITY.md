# Security model

- Passwords are hashed with Argon2 through pwdlib.
- Access tokens are short-lived signed JWTs bound to a server-side session ID. Every authenticated request checks that the session is active and not expired.
- Refresh tokens are high-entropy opaque values. Only SHA-256 hashes are stored; each refresh atomically rotates the hash, preventing token replay. Logout revokes the server-side session and invalidates its access and refresh tokens.
- User registration always creates role=user. Super Admin bootstrap must be performed out-of-band; no public registration parameter can grant admin.
- Admin endpoints require the current database role to be super_admin; role claims in an access token are not used as the authorization source.
- Project queries filter by owner_id. Extend this ownership predicate to every tenant resource.
- GitHub inspection only accepts strict HTTPS github.com owner/repository paths and rejects private repositories.
- AI keys and primary GitHub tokens are server-side environment secrets only.
- No user repository code is executed by the web process.
- Remaining pre-production controls: HTTPS-only deployment, secure client-side refresh-token storage/cookie+CSRF design, rate limits, email verification, account recovery, audit logging, CSP, dependency scanning and production database migrations.

Report vulnerabilities privately to the repository owner. Never publish credentials or exploit payloads.
