"""Logging with secret redaction, request IDs, rate limiting and audit helpers."""
import json
import logging
import re
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import AuditLog

_SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL), "[REDACTED PRIVATE KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"), "[REDACTED GITHUB TOKEN]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED GITHUB TOKEN]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED API KEY]"),
    (re.compile(r"\bAKIA[A-Z0-9]{16}\b"), "[REDACTED AWS KEY]"),
    (re.compile(r"(?i)(authorization|cookie|x-api-key)\s*[:=]\s*[^\s,;]+"), r"\1: [REDACTED]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(?:postgres(?:ql)?|postgresql\+asyncpg|redis)://[^\s\"']+"), "[REDACTED DATABASE URL]"),
    (re.compile(r"(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|refresh[_-]?token|private[_-]?key|secret[_-]?key)\b\s*[:=]\s*[\"']?[^\r\n]+"), "[REDACTED SECRET]"),
]


def redact(value: Any) -> Any:
    """Recursively redact secret-like values from log data."""
    if not settings.log_redaction_enabled:
        return value
    if isinstance(value, str):
        result = value
        for pattern, replacement in _SECRET_PATTERNS:
            result = pattern.sub(replacement, result)
        return result
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if re.search(r"(?i)token|secret|password|authorization|cookie|api_key", str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if record.args:
            try:
                record.args = tuple(redact(a) for a in record.args)
            except TypeError:
                record.args = redact(record.args)
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    root.setLevel(level)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    if settings.log_redaction_enabled:
        handler.addFilter(RedactingFilter())
    root.handlers = [handler]


logger = logging.getLogger("opbrain")


def new_request_id() -> str:
    return str(uuid.uuid4())


class RateLimiter:
    """In-memory sliding-window limiter per process. Use a shared store for multi-instance scale."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int = 60) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            raise HTTPException(
                429,
                detail="Rate limit exceeded. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = RateLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


async def write_audit(
    db: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    details: dict | None = None,
    request: Request | None = None,
) -> None:
    db.add(AuditLog(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        details=json.dumps(redact(details or {}), default=str)[:4000],
        ip_address=client_ip(request) if request is not None else "",
        created_at=datetime.now(timezone.utc),
    ))
