# Phase 8 — AI routing

## Overview

The API keeps the existing `get_ai_provider().available` and `complete(prompt)` interface while routing requests through an ordered list of OpenAI-compatible providers. This keeps the current chat integration backward-compatible.

## Configuration

Set `AI_PROVIDERS_JSON` to a JSON array in the backend environment. Never commit real credentials. Prefer `api_key_env` so the provider entry names a separate secret environment variable.

Example (illustrative model names; verify availability and current free-tier limits with each provider):

```json
[
  {
    "id": "local-ollama",
    "kind": "local",
    "base_url": "http://127.0.0.1:11434/v1",
    "model": "qwen2.5-coder:7b",
    "priority": 10,
    "timeout_seconds": 60,
    "max_retries": 0,
    "tasks": ["code", "reasoning", "general"]
  },
  {
    "id": "groq",
    "kind": "free",
    "base_url": "https://api.groq.com/openai/v1",
    "model": "llama-3.3-70b-versatile",
    "api_key_env": "GROQ_API_KEY",
    "priority": 20,
    "timeout_seconds": 35,
    "max_retries": 1,
    "tasks": ["general", "reasoning"]
  }
]
```

Provider fields:
- `id`: unique non-secret identifier.
- `kind`: `local`, `free`, or `paid`.
- `base_url`: OpenAI-compatible API base URL; the router appends `/chat/completions`.
- `model`: model identifier sent to the provider.
- `api_key_env`: optional environment variable containing the API key.
- `priority`: lower values are preferred after task matching.
- `enabled`: optional boolean, defaults to true.
- `timeout_seconds`: bounded to 1–120 seconds.
- `max_retries`: bounded to 0–2 retries per provider.
- `tasks`: optional task categories (`code`, `reasoning`, `general`).
- `headers`: optional additional string headers.

If `AI_PROVIDERS_JSON` is empty, the original `AI_BASE_URL`, `AI_API_KEY`, and `AI_MODEL` settings remain supported as a single-provider compatibility mode. For safety, this legacy entry is classified as `paid` and is not used unless `AI_ROUTING_ALLOW_PAID=true`; migrate it to an explicitly classified provider entry after confirming its pricing.

## Free-first and paid-provider safety

Paid entries are excluded unless `AI_ROUTING_ALLOW_PAID=true`. The default is false. A paid provider must be explicitly marked `kind: "paid"`; do not mislabel a paid service as free. The application cannot independently verify a provider's pricing or free-tier quotas.

Local providers do not require an API key. A local URL must be reachable from the backend runtime. For example, `127.0.0.1` refers to the backend container itself, not a developer's laptop or a separate hosting service.

## Routing and fallback

1. Classify the prompt as code, reasoning, or general using conservative keyword heuristics.
2. Filter disabled providers, providers missing required credentials, and paid providers while paid access is disabled.
3. Prefer providers explicitly matching the task, then lower numeric priority; local providers win ties.
4. Apply each provider's bounded retry and timeout settings.
5. On network, timeout, HTTP, or invalid-response errors, continue to the next eligible provider.
6. Return a generic HTTP 503 from chat if every eligible provider fails.

The chat response includes the selected provider/model, task category, attempts, and whether fallback was used. Provider credentials and raw upstream error bodies are never returned.

## Limitations and next work

- Provider configuration is currently server-environment managed; a Super Admin UI/API for managing encrypted credentials is not included in this step.
- Task detection is heuristic, not a learned classifier.
- This adapter supports non-streaming OpenAI-compatible chat completions.
- Provider rate-limit quotas and pricing are not queried automatically.
- Add provider health/circuit-breaker state, per-user usage budgets, and full integration tests before production rollout.
