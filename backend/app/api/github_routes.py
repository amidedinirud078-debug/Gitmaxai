"""Per-user GitHub App integration: connect, repositories, branches, files, pulls, issues, webhooks."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, Cookie
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..dependencies import current_user
from ..models import (
    EncryptedCredential,
    GithubOAuthState,
    GithubRepositoryAccess,
    User,
    UserGithubConnection,
)
from ..schemas import (
    GitHubInstallStartOut,
    GitHubRepositoryOut,
    UserGitHubStatusOut,
)
from ..services import github_app
from ..services.github_app import GitHubError
from ..services.github_crypto import decrypt_token, encrypt_token
from ..services.telemetry import logger, new_request_id, rate_limiter, write_audit

router = APIRouter()


def _state_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _raise(exc: GitHubError) -> None:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    raise HTTPException(exc.status_code, exc.message, headers=headers) from exc


def _strip_private(value: Any) -> Any:
    """Never include token-like fields in payloads."""
    if isinstance(value, dict):
        return {k: _strip_private(v) for k, v in value.items() if not any(t in k.lower() for t in ("token", "secret", "key"))}
    if isinstance(value, list):
        return [_strip_private(v) for v in value]
    return value


async def get_user_connection(db: AsyncSession, user_id: int) -> UserGithubConnection | None:
    result = await db.execute(select(UserGithubConnection).where(UserGithubConnection.user_id == user_id))
    return result.scalar_one_or_none()


async def require_connection_and_token(db: AsyncSession, user_id: int) -> tuple[UserGithubConnection, str]:
    connection = await get_user_connection(db, user_id)
    if connection is None:
        raise HTTPException(409, "Connect a GitHub account first")
    try:
        token = await github_app.get_installation_token(connection.installation_id)
    except GitHubError as exc:
        _raise(exc)
        raise
    return connection, token


async def require_repository_access(db: AsyncSession, user_id: int, full_name: str) -> str:
    try:
        owner, repo = github_app.validate_repo_full_name(full_name)
    except GitHubError as exc:
        _raise(exc)
        raise
    canonical = f"{owner}/{repo}"
    result = await db.execute(
        select(GithubRepositoryAccess).where(
            GithubRepositoryAccess.owner_id == user_id,
            GithubRepositoryAccess.full_name.ilike(canonical),
        )
    )
    access = result.scalar_one_or_none()
    if access is None:
        raise HTTPException(403, "This repository is not authorized for your GitHub installation")
    return access.full_name


async def _sync_repositories(db: AsyncSession, connection: UserGithubConnection, token: str) -> int:
    repositories = await github_app.list_installation_repositories(token)
    await db.execute(delete(GithubRepositoryAccess).where(GithubRepositoryAccess.owner_id == connection.user_id))
    now = datetime.now(timezone.utc)
    permissions_summary = []
    for repo in repositories:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        try:
            github_app.validate_repo_full_name(full_name)
        except GitHubError:
            continue
        permissions = repo.get("permissions") or {}
        perm_list = sorted(k for k, v in permissions.items() if v is True)
        permissions_summary.append(",".join(perm_list))
        db.add(GithubRepositoryAccess(
            owner_id=connection.user_id,
            connection_id=connection.id,
            github_repository_id=int(repo.get("id") or 0),
            full_name=full_name,
            default_branch=repo.get("default_branch") or "main",
            private=bool(repo.get("private", True)),
            description=repo.get("description"),
            permissions=",".join(perm_list)[:500],
            updated_at=now,
        ))
    await db.flush()
    return len(repositories)


@router.post("/integrations/github/sync", response_model=UserGitHubStatusOut)
async def sync_github_repositories(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    connection, token = await require_connection_and_token(db, user.id)
    try:
        count = await _sync_repositories(db, connection, token)
    except GitHubError as exc:
        _raise(exc)
        raise
    connection.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return UserGitHubStatusOut(
        configured=settings.github_app_configured, connected=True, account_login=connection.account_login,
        installation_id=connection.installation_id, repository_count=count,
    )


@router.get("/integrations/github/connect", response_model=GitHubInstallStartOut)
async def github_install_start(
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.github_app_configured:
        raise HTTPException(503, "GitHub App is not configured on this server")
    state = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(GithubOAuthState(
        id=secrets.token_urlsafe(32),
        state_hash=_state_hash(state),
        initiated_by=user.id,
        expires_at=now + timedelta(minutes=10),
    ))
    await db.commit()
    response.set_cookie(
        key="opbrain_github_install_state", value=state, httponly=True, secure=settings.secure_cookies,
        samesite="lax", path="/api/v1/integrations/github", max_age=600,
    )
    try:
        url = github_app.installation_install_url(state)
    except GitHubError as exc:
        _raise(exc)
        raise
    return GitHubInstallStartOut(authorization_url=url)


@router.get("/integrations/github/callback")
async def github_install_callback(
    request: Request,
    response: Response,
    installation_id: int | None = None,
    setup_action: str | None = None,
    state: str | None = None,
    state_cookie: str | None = Cookie(default=None, alias="opbrain_github_install_state"),
    db: AsyncSession = Depends(get_db),
):
    response.delete_cookie(key="opbrain_github_install_state", path="/api/v1/integrations/github",
                           httponly=True, secure=settings.secure_cookies, samesite="lax")
    if not state or not state_cookie or not hmac.compare_digest(state, state_cookie):
        raise HTTPException(400, "GitHub installation state validation failed")
    result = await db.execute(
        select(GithubOAuthState).where(GithubOAuthState.state_hash == _state_hash(state)).with_for_update()
    )
    state_row = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    expires_at = state_row.expires_at if state_row is not None else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if state_row is None or state_row.consumed_at is not None or expires_at <= now:
        raise HTTPException(400, "GitHub installation state is invalid, expired, or already used")
    state_row.consumed_at = now
    await db.commit()
    initiator = await db.get(User, state_row.initiated_by)
    if initiator is None or initiator.status != "active":
        raise HTTPException(403, "The user who started GitHub installation is no longer active")
    if setup_action == "request" or installation_id is None:
        raise HTTPException(400, "GitHub installation requires approval by the repository owner; try again after approval")
    if not settings.github_app_configured:
        raise HTTPException(503, "GitHub App is not configured on this server")
    try:
        installation = await github_app.get_installation(int(installation_id))
        token = await github_app.get_installation_token(int(installation_id), force_refresh=True)
    except GitHubError as exc:
        _raise(exc)
        raise
    account = installation.get("account") or {}
    account_login = str(account.get("login") or "")
    if not account_login:
        raise HTTPException(502, "GitHub returned an incomplete installation")
    permissions = installation.get("permissions") or {}
    connection = await get_user_connection(db, initiator.id)
    encrypted_token = encrypt_token(token)
    if connection is not None and connection.credential_id:
        credential = await db.get(EncryptedCredential, connection.credential_id)
        if credential is not None:
            credential.encrypted_value = encrypted_token
            credential.updated_at = now
        else:
            credential = EncryptedCredential(
                owner_id=initiator.id, provider="github_installation",
                encrypted_value=encrypted_token, created_at=now, updated_at=now,
            )
            db.add(credential)
            await db.flush()
            connection.credential_id = credential.id
    else:
        credential = EncryptedCredential(
            owner_id=initiator.id, provider="github_installation",
            encrypted_value=encrypted_token, created_at=now, updated_at=now,
        )
        db.add(credential)
        await db.flush()
    if connection is None:
        connection = UserGithubConnection(
            user_id=initiator.id, installation_id=int(installation_id), account_login=account_login,
            account_type=str(account.get("type") or "User"), credential_id=credential.id,
            permissions=",".join(sorted(k for k, v in permissions.items() if v))[:500],
            connected_at=now, updated_at=now,
        )
        db.add(connection)
    else:
        await db.execute(delete(GithubRepositoryAccess).where(GithubRepositoryAccess.connection_id == connection.id))
        connection.installation_id = int(installation_id)
        connection.account_login = account_login
        connection.account_type = str(account.get("type") or "User")
        connection.credential_id = credential.id
        connection.permissions = ",".join(sorted(k for k, v in permissions.items() if v))[:500]
        connection.updated_at = now
    await db.flush()
    try:
        count = await _sync_repositories(db, connection, token)
    except GitHubError as exc:
        await db.rollback()
        _raise(exc)
        raise
    await write_audit(db, actor_id=initiator.id, action="github.connected", resource_type="github_installation",
                      resource_id=str(installation_id), details={"account": account_login, "repositories": count},
                      request=request)
    await db.commit()
    return {
        "connected": True, "account_login": account_login, "installation_id": int(installation_id),
        "repository_count": count, "github_webhook_configured": bool(settings.github_webhook_secret),
    }


@router.get("/integrations/github/status", response_model=UserGitHubStatusOut)
async def github_status(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    connection = await get_user_connection(db, user.id)
    configured = settings.github_app_configured
    if connection is None:
        return UserGitHubStatusOut(configured=configured, connected=False, repository_count=0)
    count = len((await db.execute(
        select(GithubRepositoryAccess.id).where(GithubRepositoryAccess.owner_id == user.id)
    )).scalars().all())
    return UserGitHubStatusOut(
        configured=configured, connected=True, account_login=connection.account_login,
        installation_id=connection.installation_id, repository_count=count,
    )


@router.post("/integrations/github/disconnect", status_code=204)
async def github_disconnect(
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    connection = await get_user_connection(db, user.id)
    if connection is not None:
        installation_id = connection.installation_id
        credential_id = connection.credential_id
        await db.execute(delete(GithubRepositoryAccess).where(GithubRepositoryAccess.owner_id == user.id))
        await db.delete(connection)
        if credential_id:
            credential = await db.get(EncryptedCredential, credential_id)
            if credential is not None:
                await db.delete(credential)
        github_app.clear_installation_token_cache(installation_id)
        await write_audit(db, actor_id=user.id, action="github.disconnected", resource_type="github_installation",
                          resource_id=str(installation_id), request=request)
        await db.commit()
    return Response(status_code=204)


@router.get("/github/repositories", response_model=list[GitHubRepositoryOut])
async def list_user_repositories(
    q: str | None = Query(default=None, max_length=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(GithubRepositoryAccess).where(GithubRepositoryAccess.owner_id == user.id)
    if q:
        query = query.where(GithubRepositoryAccess.full_name.ilike(f"%{q.strip()}%"))
    query = query.order_by(GithubRepositoryAccess.full_name.asc()).limit(200)
    return list((await db.execute(query)).scalars().all())


@router.get("/github/repositories/{owner}/{repo}/branches")
async def repository_branches(
    owner: str, repo: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        branches = await github_app.list_branches(token, full_name)
    except GitHubError as exc:
        _raise(exc)
        raise
    return [{"name": b.get("name"), "sha": (b.get("commit") or {}).get("sha"), "protected": b.get("protected", False)} for b in branches]


@router.get("/github/repositories/{owner}/{repo}/tree")
async def repository_tree(
    owner: str,
    repo: str,
    branch: str | None = Query(default=None, max_length=200),
    path: str | None = Query(default=None, max_length=400),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    access = (await db.execute(select(GithubRepositoryAccess).where(
        GithubRepositoryAccess.owner_id == user.id, GithubRepositoryAccess.full_name == full_name
    ))).scalar_one()
    ref = branch or access.default_branch
    _, token = await require_connection_and_token(db, user.id)
    try:
        tree = await github_app.get_tree(token, full_name, ref)
    except GitHubError as exc:
        _raise(exc)
        raise
    entries = tree["tree"]
    prefix = (path or "").strip("/")
    if prefix:
        entries = [e for e in entries if e.get("path", "").startswith(prefix + "/")]
    safe_entries = [
        {"path": e.get("path"), "type": e.get("type"), "size": e.get("size", 0), "sha": e.get("sha")}
        for e in entries[:2000]
        if not any(part in {"secrets", "credentials", ".git"} for part in str(e.get("path", "")).lower().split("/"))
        and not str(e.get("path", "")).lower().split("/")[-1].startswith(".env")
    ]
    return {"repository": full_name, "ref": ref, "sha": tree["sha"], "truncated": tree["truncated"], "entries": safe_entries}


@router.get("/github/repositories/{owner}/{repo}/file")
async def repository_file(
    owner: str,
    repo: str,
    path: str = Query(min_length=1, max_length=500),
    ref: str | None = Query(default=None, max_length=200),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        github_app.validate_repo_path(path)
        file_data = await github_app.read_file(token, full_name, path, ref)
    except GitHubError as exc:
        _raise(exc)
        raise
    return file_data


@router.get("/github/repositories/{owner}/{repo}/search")
async def repository_code_search(
    owner: str,
    repo: str,
    q: str = Query(min_length=2, max_length=100),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"ghsearch:{user.id}", 20)
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        results = await github_app.search_code(token, full_name, q)
    except GitHubError as exc:
        _raise(exc)
        raise
    return {"repository": full_name, "results": results}


@router.get("/github/repositories/{owner}/{repo}/pulls")
async def repository_pulls(
    owner: str, repo: str, state: str = Query(default="open", pattern="^(open|closed|all)$"),
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        return await github_app.list_pull_requests(token, full_name, state)
    except GitHubError as exc:
        _raise(exc)
        raise


@router.get("/github/repositories/{owner}/{repo}/issues")
async def repository_issues(
    owner: str, repo: str, state: str = Query(default="open", pattern="^(open|closed|all)$"),
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        return await github_app.list_issues(token, full_name, state)
    except GitHubError as exc:
        _raise(exc)
        raise


class IssueIn(BaseModel):
    title: str = Field(min_length=3, max_length=250)
    body: str = Field(default="", max_length=10000)


@router.post("/github/repositories/{owner}/{repo}/issues", status_code=201)
async def create_repository_issue(
    owner: str, repo: str, payload: IssueIn,
    user: User = Depends(current_user), db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"ghwrite:{user.id}", 10)
    if not settings.enable_github_write:
        raise HTTPException(403, "GitHub write actions are disabled by server configuration")
    full_name = await require_repository_access(db, user.id, f"{owner}/{repo}")
    _, token = await require_connection_and_token(db, user.id)
    try:
        issue = await github_app.create_issue(token, full_name, title=payload.title, body=payload.body)
    except GitHubError as exc:
        _raise(exc)
        raise
    return issue


@router.post("/github/webhooks")
async def github_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    body = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    if not github_app.verify_webhook_signature(body, signature):
        raise HTTPException(401, "Invalid webhook signature")
    try:
        import json
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "Invalid webhook payload") from exc
    event = request.headers.get("x-github-event", "unknown")
    installation_id = (payload.get("installation") or {}).get("id")
    action = payload.get("action", "")
    logger.info("github webhook event=%s action=%s installation=%s", event, action, installation_id)
    if event == "installation" and action in {"deleted", "suspend"}:
        if installation_id:
            result = await db.execute(select(UserGithubConnection).where(
                UserGithubConnection.installation_id == int(installation_id)))
            connection = result.scalar_one_or_none()
            if connection is not None:
                await db.execute(delete(GithubRepositoryAccess).where(
                    GithubRepositoryAccess.connection_id == connection.id))
                credential_id = connection.credential_id
                await db.delete(connection)
                if credential_id:
                    credential = await db.get(EncryptedCredential, credential_id)
                    if credential is not None:
                        await db.delete(credential)
                github_app.clear_installation_token_cache(int(installation_id))
                await write_audit(db, actor_id=connection.user_id, action=f"github.webhook.{event}.{action}",
                                  resource_type="github_installation", resource_id=str(installation_id))
                await db.commit()
    return {"received": True, "event": event, "request_id": new_request_id()}
