"""Admin dashboard: users, usage, audit, providers, flags and system health."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..dependencies import require_admin
from ..models import (
    AgentTask,
    AuditLog,
    Conversation,
    Message,
    UsageEvent,
    User,
)
from ..schemas import AuditLogOut, UsageSummaryOut, UserProfileOut
from ..services.ai_gateway import get_ai_provider
from ..services.telemetry import write_audit

router = APIRouter()


@router.get("/admin/overview")
async def admin_overview(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users_total = (await db.execute(select(func.count(User.id)))).scalar_one()
    users_active = (await db.execute(select(func.count(User.id)).where(User.status == "active"))).scalar_one()
    conversations = (await db.execute(select(func.count(Conversation.id)))).scalar_one()
    messages = (await db.execute(select(func.count(Message.id)))).scalar_one()
    tasks_total = (await db.execute(select(func.count(AgentTask.id)))).scalar_one()
    tasks_pending = (await db.execute(
        select(func.count(AgentTask.id)).where(AgentTask.status == "awaiting_approval")
    )).scalar_one()
    since = datetime.now(timezone.utc) - timedelta(days=7)
    usage_rows = (await db.execute(select(UsageEvent).where(UsageEvent.created_at >= since))).scalars().all()
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
    provider = get_ai_provider()
    return {
        "admin_only": True,
        "user_count": users_total,
        "users": {"total": users_total, "active": users_active},
        "conversations": conversations,
        "messages": messages,
        "agent_tasks": {"total": tasks_total, "awaiting_approval": tasks_pending},
        "usage_7d": {
            "requests": len(usage_rows),
            "input_tokens": sum(r.input_tokens for r in usage_rows),
            "output_tokens": sum(r.output_tokens for r in usage_rows),
            "errors": sum(1 for r in usage_rows if r.status == "error"),
        },
        "system": {
            "app": "ok",
            "database": "ok" if db_ok else "unavailable",
            "ai_provider": "configured" if provider.available else "not_configured",
            "github_app": "configured" if settings.github_app_configured else "not_configured",
        },
        "flags": {
            "enable_github_write": settings.enable_github_write,
            "enable_agent_execution": settings.enable_agent_execution,
            "enable_user_api_keys": settings.enable_user_api_keys,
        },
    }


@router.get("/admin/users", response_model=list[UserProfileOut])
async def admin_list_users(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).order_by(User.id.asc()))
    return [UserProfileOut.model_validate(u) for u in result.scalars().all()]


class StatusUpdateIn(BaseModel):
    status: str


@router.patch("/admin/users/{user_id}/status", response_model=UserProfileOut)
async def admin_update_user_status(
    user_id: int,
    payload: StatusUpdateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if payload.status not in {"active", "suspended"}:
        raise HTTPException(422, "status must be active or suspended")
    if user_id == admin.id and payload.status == "suspended":
        raise HTTPException(409, "You cannot suspend your own account")
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    target.status = payload.status
    target.updated_at = datetime.now(timezone.utc)
    await write_audit(db, actor_id=admin.id, action="admin.user_status_changed", resource_type="user",
                      resource_id=str(target.id), details={"status": payload.status}, request=request)
    await db.commit()
    await db.refresh(target)
    return UserProfileOut.model_validate(target)


@router.get("/admin/usage", response_model=UsageSummaryOut)
async def admin_usage(
    days: int = Query(default=30, ge=1, le=365),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (await db.execute(select(UsageEvent).where(UsageEvent.created_at >= since))).scalars().all()
    requests = len(rows)
    by_model: dict[str, dict] = {}
    for r in rows:
        item = by_model.setdefault(r.model or "unknown", {"model": r.model or "unknown", "requests": 0,
                                                           "input_tokens": 0, "output_tokens": 0, "errors": 0})
        item["requests"] += 1
        item["input_tokens"] += r.input_tokens
        item["output_tokens"] += r.output_tokens
        item["errors"] += 1 if r.status == "error" else 0
    return UsageSummaryOut(
        requests=requests,
        input_tokens=sum(r.input_tokens for r in rows),
        output_tokens=sum(r.output_tokens for r in rows),
        errors=sum(1 for r in rows if r.status == "error"),
        avg_latency_ms=round(sum(r.latency_ms for r in rows) / requests, 1) if requests else 0.0,
        by_model=list(by_model.values()),
    )


@router.get("/admin/audit", response_model=list[AuditLogOut])
async def admin_audit(
    limit: int = Query(default=100, ge=1, le=500),
    action: str | None = Query(default=None, max_length=80),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.ilike(f"%{action}%"))
    query = query.order_by(AuditLog.created_at.desc()).limit(limit)
    return list((await db.execute(query)).scalars().all())


@router.get("/admin/agent-tasks")
async def admin_agent_tasks(
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(AgentTask, User.email)
        .join(User, User.id == AgentTask.owner_id)
        .order_by(AgentTask.created_at.desc()).limit(limit)
    )).all()
    return [
        {
            "id": t.id, "owner_email": email, "repository": t.repository_full_name, "branch": t.base_branch,
            "status": t.status, "task_type": t.task_type, "tests_run": t.tests_run,
            "commit_sha": t.commit_sha, "pull_request_url": t.pull_request_url,
            "created_at": t.created_at.isoformat(),
        }
        for t, email in rows
    ]


@router.get("/admin/providers")
async def admin_providers(_: User = Depends(require_admin)):
    provider = get_ai_provider()
    return {
        "provider": provider.name,
        "configured": provider.available,
        "default_model": settings.gateway_default_model,
        "models": [m["id"] for m in provider.list_models()],
        "github_app_configured": settings.github_app_configured,
        "github_webhook_configured": bool(settings.github_webhook_secret),
        # Never return keys, tokens or endpoint credentials.
        "secrets_present": {
            "ai_gateway_api_key": bool(settings.gateway_api_key),
            "github_private_key": bool(settings.github_private_key),
            "github_client_secret": bool(settings.github_client_secret),
            "encryption_key": bool(settings.credential_encryption_key),
        },
    }


class FlagsIn(BaseModel):
    enable_github_write: bool | None = None
    enable_agent_execution: bool | None = None
    enable_user_api_keys: bool | None = None


@router.get("/admin/flags")
async def admin_get_flags(_: User = Depends(require_admin)):
    return {
        "enable_github_write": settings.enable_github_write,
        "enable_agent_execution": settings.enable_agent_execution,
        "enable_user_api_keys": settings.enable_user_api_keys,
        "limits": {
            "max_agent_task_seconds": settings.max_agent_task_seconds,
            "max_agent_tool_calls": settings.max_agent_tool_calls,
            "max_upload_bytes": settings.max_upload_bytes,
            "rate_limit_per_minute": settings.rate_limit_per_minute,
        },
        "note": "Changes apply to this process until restart; set the matching environment variables for durable values.",
    }


@router.patch("/admin/flags")
async def admin_update_flags(
    payload: FlagsIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    changed = {}
    for field in ("enable_github_write", "enable_agent_execution", "enable_user_api_keys"):
        value = getattr(payload, field)
        if value is not None:
            setattr(settings, field, value)
            changed[field] = value
    await write_audit(db, actor_id=admin.id, action="admin.flags_updated", resource_type="settings",
                      resource_id="flags", details=changed, request=request)
    await db.commit()
    return await admin_get_flags(admin)


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_status = "unavailable"
    provider = get_ai_provider()
    payload = {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": "opbrain-api",
        "database": db_status,
        "ai_provider": "configured" if provider.available else "not_configured",
        "github_app": "configured" if settings.github_app_configured else "not_configured",
    }
    status_code = 200 if db_status == "ok" else 503
    return JSONResponse(payload, status_code=status_code)
