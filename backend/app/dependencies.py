from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from .database import get_db
from .models import User
from .security import decode_access_token
bearer = HTTPBearer(auto_error=False)
async def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: AsyncSession = Depends(get_db)) -> User:
    if credentials is None:
        raise HTTPException(401, "Authentication required")
    claims = decode_access_token(credentials.credentials)
    result = await db.execute(select(User).where(User.id == int(claims["sub"])))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(401, "User session is no longer valid")
    return user
async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "super_admin":
        raise HTTPException(403, "Super Admin permission required")
    return user
