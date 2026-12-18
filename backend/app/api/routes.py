from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import get_db
from ..models import User, Project, RepositorySubmission
from ..schemas import RegisterIn, LoginIn, TokenOut, UserOut, ProjectIn, ProjectOut
from ..security import hash_password, verify_password, create_access_token
from ..dependencies import current_user, require_admin
from ..services.github_inspector import inspect_public_repo
from ..services.ai_provider import get_ai_provider
api_router = APIRouter()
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
async def login(payload: LoginIn, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return TokenOut(access_token=create_access_token(user.id, user.role))
@api_router.get("/auth/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user
@api_router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(payload: ProjectIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = Project(owner_id=user.id, name=payload.name, description=payload.description)
    db.add(project)
    await db.commit()
    await db.refresh(project)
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
@api_router.get("/admin/overview")
async def admin_overview(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    users = await db.execute(select(User.id))
    return {"user_count": len(users.scalars().all()), "admin_only": True}
