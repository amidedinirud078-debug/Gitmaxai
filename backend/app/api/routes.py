import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, Cookie
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import AuthSession, User, Project, RepositorySubmission
from ..schemas import RegisterIn, LoginIn, TokenOut, RoleUpdateIn, UserOut, SessionOut, ProjectIn, ProjectOut
from ..security import hash_password, verify_password, create_access_token, decode_access_token
from ..dependencies import bearer, current_user, require_admin
from ..config import settings
from ..services.github_inspector import inspect_public_repo
from ..services.ai_provider import get_ai_provider

api_router = APIRouter()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def _issue_session(user: User) -> tuple[AuthSession, str, str]:
    now = datetime.now(timezone.utc)
    session_id = secrets.token_urlsafe(32)
    refresh_token = _new_refresh_token()
    session = AuthSession(
        id=session_id,
        user_id=user.id,
        refresh_token_hash=_token_hash(refresh_token),
        expires_at=now + timedelta(minutes=settings.access_token_expire_minutes),
        refresh_expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    access_token = create_access_token(user.id, user.role, session_id)
    return session, access_token, refresh_token


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/api/v1/auth",
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/api/v1/auth",
    )


def _check_browser_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.cors_origin_list:
        raise HTTPException(403, "Untrusted browser origin")


@api_router.get("/system/health")
async def health():
    return {"status": "ok", "service": "opbrain-api"}


@api_router.post("/auth/register", response_model=UserOut, status_code=201)
async def register(payload: RegisterIn, db: AsyncSession = Depends(get_db)):
    email = payload.email.lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(409, "Email already registered")
    user = User(email=email, password_hash=hash_password(payload.password), role="user")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@api_router.post("/auth/login", response_model=TokenOut)
async def login(
    payload: LoginIn,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    session, access_token, refresh_token = _issue_session(user)
    db.add(session)
    await db.commit()
    _set_refresh_cookie(response, refresh_token)
    return TokenOut(access_token=access_token)


@api_router.post("/auth/refresh", response_model=TokenOut)
async def refresh_session(
    request: Request,
    response: Response,
    refresh_token: str | None = Cookie(default=None, alias=settings.refresh_cookie_name),
    db: AsyncSession = Depends(get_db),
):
    _check_browser_origin(request)
    if not refresh_token:
        raise HTTPException(401, "Refresh cookie is missing")
    now = datetime.now(timezone.utc)
    old_hash = _token_hash(refresh_token)
    result = await db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(
            AuthSession.refresh_token_hash == old_hash,
            AuthSession.revoked_at.is_(None),
            AuthSession.refresh_expires_at > now,
        )
    )
    record = result.one_or_none()
    if record is None:
        _clear_refresh_cookie(response)
        raise HTTPException(401, "Refresh session is invalid, expired, or already used")
    session, user = record
    new_refresh = _new_refresh_token()
    new_expiry = now + timedelta(minutes=settings.access_token_expire_minutes)
    changed = await db.execute(
        update(AuthSession)
        .where(
            AuthSession.id == session.id,
            AuthSession.refresh_token_hash == old_hash,
            AuthSession.revoked_at.is_(None),
            AuthSession.refresh_expires_at > now,
        )
        .values(refresh_token_hash=_token_hash(new_refresh), expires_at=new_expiry)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        await db.rollback()
        raise HTTPException(401, "Refresh token has already been used")
    await db.commit()
    _set_refresh_cookie(response, new_refresh)
    return TokenOut(access_token=create_access_token(user.id, user.role, session.id))


@api_router.post("/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
):
    _check_browser_origin(request)
    claims = decode_access_token(credentials.credentials)
    await db.execute(
        update(AuthSession)
        .where(
            AuthSession.id == claims["sid"],
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=response.headers)


@api_router.post("/auth/logout-all", status_code=204)
async def logout_all(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    _check_browser_origin(request)
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()
    _clear_refresh_cookie(response)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=response.headers)


@api_router.get("/auth/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: User = Depends(current_user),
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: AsyncSession = Depends(get_db),
):
    claims = decode_access_token(credentials.credentials)
    result = await db.execute(
        select(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.refresh_expires_at > datetime.now(timezone.utc),
        )
        .order_by(AuthSession.created_at.desc())
    )
    return [
        SessionOut(
            id=session.id,
            created_at=session.created_at,
            expires_at=session.expires_at,
            refresh_expires_at=session.refresh_expires_at,
            is_current=session.id == claims["sid"],
        )
        for session in result.scalars().all()
    ]


@api_router.delete("/auth/sessions/{session_id}", status_code=204)
async def revoke_session(
    session_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user.id)
    )
    session = result.scalar_one_or_none()
    if session is None or session.revoked_at is not None:
        raise HTTPException(404, "Session not found")
    session.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@api_router.get("/auth/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user


@api_router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(payload: ProjectIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = Project(owner_id=user.id, name=payload.name, description=payload.description)
    db.add(project)
    # Refresh while the transaction-local RLS tenant context is still active.
    await db.flush()
    await db.refresh(project)
    await db.commit()
    return project


@api_router.get("/projects", response_model=list[ProjectOut])
async def list_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).where(Project.owner_id == user.id).order_by(Project.id.desc()))
    return list(result.scalars().all())


@api_router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: int, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(404, "Project not found")
    await db.delete(project)
    await db.commit()


@api_router.post("/repositories/analyze")
async def analyze_repository(payload: dict, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    url = str(payload.get("url", ""))
    info = await inspect_public_repo(url)
    db.add(RepositorySubmission(owner_id=user.id, url=url, status="analyzed", summary=info.get("summary", "")))
    await db.commit()
    return {"repository": info, "notice": "Metadata only; source indexing is not yet enabled."}


@api_router.post("/chat")
async def chat(payload: dict, user: User = Depends(current_user)):
    prompt = str(payload.get("message", "")).strip()
    if not prompt or len(prompt) > 12000:
        raise HTTPException(422, "Message must contain 1–12000 characters")
    provider = get_ai_provider()
    if not provider.available:
        return {"message": "AI provider is not configured. Set server-side AI_BASE_URL, AI_API_KEY and AI_MODEL.", "mode": "unconfigured"}
    return {"message": await provider.complete(prompt), "mode": "provider"}


@api_router.get("/admin/users", response_model=list[UserOut])
async def admin_list_users(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).order_by(User.id.asc()))
    return list(result.scalars().all())


@api_router.patch("/admin/users/{user_id}/role", response_model=UserOut)
async def admin_update_user_role(
    user_id: int,
    payload: RoleUpdateIn,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if user_id == admin.id and payload.role != admin.role:
        raise HTTPException(409, "You cannot change your own Super Admin role")
    result = await db.execute(select(User).where(User.id == user_id))
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(404, "User not found")
    if target.role == "super_admin" and payload.role != "super_admin":
        count_result = await db.execute(select(func.count(User.id)).where(User.role == "super_admin"))
        if count_result.scalar_one() <= 1:
            raise HTTPException(409, "Cannot remove the last Super Admin")
    target.role = payload.role
    await db.commit()
    await db.refresh(target)
    return target


@api_router.get("/admin/overview")
async def admin_overview(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = await db.execute(select(User.id))
    return {"user_count": len(users.scalars().all()), "admin_only": True}
