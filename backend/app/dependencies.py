import hashlib
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_db, set_tenant_context, set_admin_context
from .models import ApiKey, AuthSession, User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None and x_api_key:
        # Platform API key authentication (feature-flagged at creation time).
        key_hash = hash_api_key(x_api_key)
        result = await db.execute(
            select(ApiKey, User)
            .join(User, User.id == ApiKey.owner_id)
            .where(ApiKey.key_hash == key_hash, ApiKey.revoked_at.is_(None))
        )
        record = result.one_or_none()
        if record is None:
            raise HTTPException(401, "Invalid API key")
        api_key, user = record
        now = datetime.now(timezone.utc)
        expires = api_key.expires_at
        if expires is not None and expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires is not None and expires <= now:
            raise HTTPException(401, "API key has expired")
        if user.status != "active":
            raise HTTPException(403, "Account is suspended")
        await db.execute(update(ApiKey).where(ApiKey.id == api_key.id).values(last_used_at=now))
        await set_tenant_context(db, user.id)
        user._api_key_id = api_key.id  # type: ignore[attr-defined]
        user._api_key_scopes = {scope for scope in api_key.scopes.split(",") if scope}  # type: ignore[attr-defined]
        return user

    if credentials is None:
        raise HTTPException(401, "Authentication required")
    claims = decode_access_token(credentials.credentials)
    session_id = claims.get("sid")
    try:
        user_id = int(claims["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(401, "Invalid session claims") from exc
    if not session_id:
        raise HTTPException(401, "Session is not valid; please sign in again")

    result = await db.execute(
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            User.id == user_id,
            AuthSession.id == session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(timezone.utc),
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(401, "User session is no longer valid")
    if user.status != "active":
        raise HTTPException(403, "Account is suspended")

    # Establish tenant identity only after validating the signed token and live DB session.
    await set_tenant_context(db, user.id)
    return user


async def require_admin(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    if user.role != "super_admin":
        raise HTTPException(403, "Super Admin permission required")
    await set_admin_context(db)
    return user


def enforce_api_key_scope(user: User, scope: str) -> None:
    """Session tokens have full user scope; platform API keys are restricted to their scopes."""
    scopes = getattr(user, "_api_key_scopes", None)
    if scopes is not None and scope not in scopes:
        raise HTTPException(403, f"API key is missing required scope: {scope}")
