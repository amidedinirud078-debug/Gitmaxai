"""User profile, settings, notifications, account export/deletion and platform API keys."""
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..dependencies import current_user, hash_api_key
from ..models import (
    AgentTask,
    AuthSession,
    ApiKey,
    Conversation,
    GithubConnection,
    Message,
    Notification,
    Project,
    User,
    UserSettings,
)
from ..schemas import (
    ApiKeyCreatedOut,
    ApiKeyIn,
    ApiKeyOut,
    NotificationOut,
    ProfileUpdateIn,
    SettingsIn,
    SettingsOut,
    UserProfileOut,
)
from ..security import hash_password, verify_password
from ..services.telemetry import rate_limiter, write_audit

router = APIRouter()


async def _get_settings(db: AsyncSession, user_id: int) -> UserSettings:
    record = await db.get(UserSettings, user_id)
    if record is None:
        now = datetime.now(timezone.utc)
        record = UserSettings(owner_id=user_id, language="en", theme="dark", email_notifications=False,
                              created_at=now, updated_at=now)
        db.add(record)
        await db.flush()
    return record


@router.get("/profile", response_model=UserProfileOut)
async def get_profile(user: User = Depends(current_user)):
    return UserProfileOut.model_validate(user)


@router.patch("/profile", response_model=UserProfileOut)
async def update_profile(
    payload: ProfileUpdateIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    user.display_name = payload.display_name.strip()
    user.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)
    return UserProfileOut.model_validate(user)


@router.get("/settings", response_model=SettingsOut)
async def get_settings(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    record = await _get_settings(db, user.id)
    await db.commit()
    return record


@router.patch("/settings", response_model=SettingsOut)
async def update_settings(
    payload: SettingsIn,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    record = await _get_settings(db, user.id)
    if payload.language is not None:
        record.language = payload.language
    if payload.theme is not None:
        record.theme = payload.theme
    if payload.email_notifications is not None:
        record.email_notifications = payload.email_notifications
    record.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(record)
    return record


@router.get("/notifications", response_model=list[NotificationOut])
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(Notification).where(Notification.owner_id == user.id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    query = query.order_by(Notification.created_at.desc()).limit(limit)
    return list((await db.execute(query)).scalars().all())


@router.post("/notifications/{notification_id}/read", status_code=204)
async def mark_notification_read(
    notification_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Notification).where(
        Notification.id == notification_id, Notification.owner_id == user.id))
    notification = result.scalar_one_or_none()
    if notification is None:
        raise HTTPException(404, "Notification not found")
    notification.read_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=204)


@router.post("/notifications/read-all", status_code=204)
async def mark_all_notifications_read(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(update(Notification).where(
        Notification.owner_id == user.id, Notification.read_at.is_(None)
    ).values(read_at=datetime.now(timezone.utc)))
    await db.commit()
    return Response(status_code=204)


@router.get("/account/export")
async def export_account(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    conversations = (await db.execute(select(Conversation).where(Conversation.owner_id == user.id))).scalars().all()
    messages = (await db.execute(select(Message).where(Message.owner_id == user.id).order_by(Message.created_at.asc()))).scalars().all()
    projects = (await db.execute(select(Project).where(Project.owner_id == user.id))).scalars().all()
    tasks = (await db.execute(select(AgentTask).where(AgentTask.owner_id == user.id))).scalars().all()
    settings_record = await db.get(UserSettings, user.id)
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": {"id": user.id, "email": user.email, "display_name": user.display_name,
                 "role": user.role, "status": user.status, "created_at": user.created_at.isoformat()},
        "settings": {"language": settings_record.language if settings_record else "en",
                     "theme": settings_record.theme if settings_record else "dark",
                     "email_notifications": settings_record.email_notifications if settings_record else False},
        "projects": [{"id": p.id, "name": p.name, "description": p.description} for p in projects],
        "conversations": [
            {"id": c.id, "title": c.title, "model": c.model, "archived": c.archived_at is not None,
             "created_at": c.created_at.isoformat(),
             "messages": [{"role": m.role, "content": m.content, "model": m.model, "created_at": m.created_at.isoformat()}
                          for m in messages if m.conversation_id == c.id]}
            for c in conversations
        ],
        "agent_tasks": [{"id": t.id, "repository": t.repository_full_name, "branch": t.base_branch,
                         "status": t.status, "prompt": t.prompt, "summary": t.summary,
                         "created_at": t.created_at.isoformat()} for t in tasks],
        "note": "Secrets, tokens and credentials are never included in exports.",
    }


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


@router.post("/account/delete", status_code=204)
async def delete_account(
    payload: DeleteAccountIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"delete:{user.id}", 5)
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Password is incorrect")
    # Remove the platform primary GitHub connection if this account owns it (FK is RESTRICT).
    primary = (await db.execute(select(GithubConnection).where(GithubConnection.connected_by == user.id))).scalars().all()
    for connection in primary:
        await db.delete(connection)
        await db.flush()
    await db.execute(delete(Notification).where(Notification.owner_id == user.id))
    await write_audit(db, actor_id=user.id, action="account.deleted", resource_type="user",
                      resource_id=str(user.id), request=request)
    await db.delete(user)
    await db.commit()
    return Response(status_code=204)


@router.post("/api-keys", response_model=ApiKeyCreatedOut, status_code=201)
async def create_api_key(
    payload: ApiKeyIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.enable_user_api_keys:
        raise HTTPException(403, "User API keys are disabled by server configuration")
    active = (await db.execute(select(ApiKey.id).where(
        ApiKey.owner_id == user.id, ApiKey.revoked_at.is_(None)))).scalars().all()
    if len(active) >= 10:
        raise HTTPException(409, "API key limit reached; revoke an unused key first")
    prefix = "opb_" + secrets.token_hex(4)
    secret_part = secrets.token_urlsafe(32)
    plaintext = f"{prefix}_{secret_part}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=payload.expires_in_days) if payload.expires_in_days else None
    api_key = ApiKey(
        owner_id=user.id, name=payload.name.strip(), prefix=prefix, key_hash=hash_api_key(plaintext),
        scopes=",".join(payload.scopes), expires_at=expires_at, rate_limit_per_minute=payload.rate_limit_per_minute,
        created_at=now,
    )
    db.add(api_key)
    await write_audit(db, actor_id=user.id, action="api_key.created", resource_type="api_key",
                      resource_id=api_key.id, details={"name": api_key.name, "scopes": api_key.scopes},
                      request=request)
    await db.commit()
    await db.refresh(api_key)
    return ApiKeyCreatedOut(**ApiKeyOut.model_validate(api_key).model_dump(), plaintext_key=plaintext)


@router.get("/api-keys", response_model=list[ApiKeyOut])
async def list_api_keys(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if not settings.enable_user_api_keys:
        raise HTTPException(403, "User API keys are disabled by server configuration")
    result = await db.execute(select(ApiKey).where(ApiKey.owner_id == user.id).order_by(ApiKey.created_at.desc()))
    return list(result.scalars().all())


@router.delete("/api-keys/{key_id}", status_code=204)
async def revoke_api_key(
    key_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.enable_user_api_keys:
        raise HTTPException(403, "User API keys are disabled by server configuration")
    result = await db.execute(select(ApiKey).where(ApiKey.id == key_id, ApiKey.owner_id == user.id))
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(404, "API key not found")
    api_key.revoked_at = datetime.now(timezone.utc)
    await write_audit(db, actor_id=user.id, action="api_key.revoked", resource_type="api_key",
                      resource_id=api_key.id, request=request)
    await db.commit()
    return Response(status_code=204)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


@router.post("/account/change-password", status_code=204)
async def change_password(
    payload: ChangePasswordIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"password:{user.id}", 5)
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(401, "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = datetime.now(timezone.utc)
    # Rotate sessions: revoke every existing session so old tokens stop working.
    await db.execute(update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    ).values(revoked_at=datetime.now(timezone.utc)))
    await write_audit(db, actor_id=user.id, action="account.password_changed", resource_type="user",
                      resource_id=str(user.id), request=request)
    await db.commit()
    return Response(status_code=204)
