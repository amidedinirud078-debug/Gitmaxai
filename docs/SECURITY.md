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