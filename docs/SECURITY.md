# Security model

- Passwords are hashed with Argon2 through pwdlib.
- API sessions are signed short-lived JWTs. Add refresh-token rotation, revocation and secure cookie/CSRF handling before public production use.
- User registration always creates role=user. Admin bootstrap must be performed out-of-band; no public registration parameter can grant admin.
- Project queries filter by owner_id. Extend this ownership predicate to every tenant resource.
- GitHub inspection only accepts strict HTTPS github.com owner/repository paths and rejects private repositories.
- AI keys and primary GitHub tokens are server-side environment secrets only.
- No user repository code is executed by the web process.
- Apply rate limits, email verification, account recovery, audit logging, CSP, dependency scanning and production database migrations before launch.

Report vulnerabilities privately to the repository owner. Never publish credentials or exploit payloads.
