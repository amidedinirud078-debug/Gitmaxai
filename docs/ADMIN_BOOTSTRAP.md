# Super Admin bootstrap

1. Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD in the private backend environment. Use a unique password with at least 16 characters.
2. From the backend directory, apply migrations first: `alembic upgrade head`.
3. Then run: `python -m scripts.bootstrap_admin`.
4. Remove BOOTSTRAP_ADMIN_PASSWORD from the process environment after the command.
5. Never expose a public endpoint that accepts a role or creates administrators.

The helper refuses to promote an existing account.
