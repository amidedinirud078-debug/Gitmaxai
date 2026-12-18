from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_db, set_tenant_context, set_admin_context
from .models import AuthSession, User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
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
