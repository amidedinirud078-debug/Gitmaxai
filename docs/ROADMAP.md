# Roadmap status

Implemented in this release (v1.0):
- Auth/RBAC, projects, repository indexing, knowledge (previous phases)
- Persistent chat with streaming, cancel, regenerate, model selector, usage metering
- Per-user GitHub App integration (least privilege), webhook verification, disconnect
- Coding agent with allowlisted tools, diff preview, secret scan, explicit approval, idempotent commit/PR
- Admin dashboard, audit log, feature flags, provider status
- Settings, notifications (in-app), account export/delete, password change, feature-flagged API keys
- Render blueprint, migration 0005, security headers, CSRF origin checks, rate limits, log redaction

Next:
- Background worker/queue for long-running agent tasks
- Isolated sandbox runner with resource and network limits
- Email provider integration (verification, password reset, notifications)
- Shared rate-limit store (Redis) and distributed session cache
- Semantic retrieval (pgvector) and incremental repository indexing
- Admin MFA
