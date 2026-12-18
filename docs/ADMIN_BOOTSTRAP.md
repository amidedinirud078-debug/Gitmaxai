# Super Admin bootstrap

1. Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD in the private backend environment. Use a unique password with at least 16 characters.
2. From the backend directory, run: `python -m scripts.bootstrap_admin`.
3. Remove BOOTSTRAP_ADMIN_PASSWORD from the process environment after the command.
4. Never expose a public endpoint that accepts a role or creates administrators.

The helper refuses to promote an existing account.
