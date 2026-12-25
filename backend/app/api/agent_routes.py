"""Coding agent task endpoints with explicit approval-gated commit and PR creation."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..dependencies import current_user, enforce_api_key_scope
from ..models import (
    AgentFileChange,
    AgentTask,
    AgentTaskEvent,
    GithubRepositoryAccess,
    Notification,
    User,
)
from ..schemas import (
    AgentFileChangeOut,
    AgentTaskDetailOut,
    AgentTaskEventOut,
    AgentTaskIn,
    AgentTaskOut,
    ApprovalIn,
    CommitIn,
    PullRequestIn,
)
from ..services import github_app
from ..services.agent_runtime import add_event, execute_task
from ..services.github_app import GitHubError
from ..services.telemetry import rate_limiter, write_audit
from .github_routes import require_connection_and_token, require_repository_access

router = APIRouter()

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


def _raise(exc: GitHubError) -> None:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    raise HTTPException(exc.status_code, exc.message, headers=headers) from exc


def _task_out(task: AgentTask) -> AgentTaskOut:
    return AgentTaskOut.model_validate(task)


async def _owned_task(db: AsyncSession, task_id: str, user_id: int) -> AgentTask:
    result = await db.execute(select(AgentTask).where(AgentTask.id == task_id, AgentTask.owner_id == user_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "Agent task not found")
    return task


async def _task_detail(db: AsyncSession, task: AgentTask) -> AgentTaskDetailOut:
    events = (await db.execute(
        select(AgentTaskEvent).where(AgentTaskEvent.task_id == task.id, AgentTaskEvent.owner_id == task.owner_id)
        .order_by(AgentTaskEvent.created_at.asc(), AgentTaskEvent.id.asc())
    )).scalars().all()
    changes = (await db.execute(
        select(AgentFileChange).where(AgentFileChange.task_id == task.id, AgentFileChange.owner_id == task.owner_id)
        .order_by(AgentFileChange.id.asc())
    )).scalars().all()
    return AgentTaskDetailOut(
        **_task_out(task).model_dump(),
        events=[AgentTaskEventOut.model_validate(e) for e in events],
        file_changes=[AgentFileChangeOut.model_validate(c) for c in changes],
    )


@router.post("/agent/tasks", response_model=AgentTaskDetailOut, status_code=201)
async def create_agent_task(
    payload: AgentTaskIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"agent:{user.id}", 10)
    if not settings.enable_agent_execution:
        raise HTTPException(503, "Agent execution is disabled by server configuration")
    connection, _ = await require_connection_and_token(db, user.id)
    full_name = await require_repository_access(db, user.id, payload.repository)
    access = (await db.execute(select(GithubRepositoryAccess).where(
        GithubRepositoryAccess.owner_id == user.id, GithubRepositoryAccess.full_name == full_name
    ))).scalar_one()
    branch = (payload.branch or access.default_branch or "main").strip()
    allowed_models = [m["id"] for m in settings.configured_models]
    model = (payload.model or settings.gateway_default_model or "").strip()
    if allowed_models and model and model not in allowed_models:
        raise HTTPException(422, "Selected model is not available on this server")
    if not model and allowed_models:
        model = allowed_models[0]
    now = datetime.now(timezone.utc)
    task = AgentTask(
        owner_id=user.id, repository_full_name=full_name, base_branch=branch,
        task_type=payload.task_type, prompt=payload.prompt.strip(), model=model,
        status="queued", created_at=now, updated_at=now,
    )
    db.add(task)
    await db.flush()
    await add_event(db, task, "queued", f"Task queued for {full_name}@{branch} ({payload.task_type}).")
    await write_audit(db, actor_id=user.id, action="agent.task_created", resource_type="agent_task",
                      resource_id=task.id, details={"repository": full_name, "branch": branch,
                                                    "task_type": payload.task_type}, request=request)
    await db.commit()
    await execute_task(db, task, connection.installation_id)
    await db.commit()
    await db.refresh(task)
    return await _task_detail(db, task)


@router.get("/agent/tasks", response_model=list[AgentTaskOut])
async def list_agent_tasks(
    status: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    enforce_api_key_scope(user, "agent:read")
    query = select(AgentTask).where(AgentTask.owner_id == user.id)
    if status:
        query = query.where(AgentTask.status == status)
    query = query.order_by(AgentTask.created_at.desc()).offset(offset).limit(limit)
    return [_task_out(t) for t in (await db.execute(query)).scalars().all()]


@router.get("/agent/tasks/{task_id}", response_model=AgentTaskDetailOut)
async def get_agent_task(task_id: str, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    enforce_api_key_scope(user, "agent:read")
    task = await _owned_task(db, task_id, user.id)
    return await _task_detail(db, task)


@router.post("/agent/tasks/{task_id}/cancel", response_model=AgentTaskOut)
async def cancel_agent_task(
    task_id: str,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await _owned_task(db, task_id, user.id)
    if task.status in TERMINAL_STATUSES:
        raise HTTPException(409, "Task is already finished and cannot be cancelled")
    task.cancel_requested = True
    if task.status != "committing":
        task.status = "cancelled"
        task.completed_at = datetime.now(timezone.utc)
        task.updated_at = task.completed_at
        await add_event(db, task, "cancelled", "Task was cancelled by the user.")
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


@router.post("/agent/tasks/{task_id}/approve", response_model=AgentTaskOut)
async def approve_agent_task(
    task_id: str,
    payload: ApprovalIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    task = await _owned_task(db, task_id, user.id)
    if task.status != "awaiting_approval":
        raise HTTPException(409, "Only tasks awaiting approval can be approved")
    now = datetime.now(timezone.utc)
    if payload.approve:
        task.status = "approved"
        task.approved_at = now
        task.approved_by = user.id
        task.updated_at = now
        await add_event(db, task, "approved", "User explicitly approved the proposed changes. No commit has been made yet.")
    else:
        task.status = "cancelled"
        task.cancel_requested = True
        task.completed_at = now
        task.updated_at = now
        await add_event(db, task, "rejected", "User rejected the proposed changes.")
    await write_audit(db, actor_id=user.id, action="agent.task_approved" if payload.approve else "agent.task_rejected",
                      resource_type="agent_task", resource_id=task.id, details={"note": payload.note}, request=request)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


@router.post("/agent/tasks/{task_id}/commit", response_model=AgentTaskOut)
async def commit_agent_task(
    task_id: str,
    payload: CommitIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"ghwrite:{user.id}", 10)
    task = await _owned_task(db, task_id, user.id)
    if not settings.enable_github_write:
        raise HTTPException(403, "GitHub write actions are disabled by server configuration")
    # Idempotency: a committed task returns its existing result without another push.
    if task.commit_sha:
        return _task_out(task)
    if task.approved_at is None or task.status != "approved":
        raise HTTPException(409, "Explicit approval is required before committing")
    changes = (await db.execute(
        select(AgentFileChange).where(AgentFileChange.task_id == task.id, AgentFileChange.owner_id == user.id)
        .order_by(AgentFileChange.id.asc())
    )).scalars().all()
    if not changes:
        raise HTTPException(409, "Task has no proposed file changes to commit")
    full_name = await require_repository_access(db, user.id, task.repository_full_name)
    connection, token = await require_connection_and_token(db, user.id)
    branch = task.work_branch or f"agent/task-{task.id[:8]}"
    message = payload.commit_message.strip() or f"Agent task: {task.prompt[:80]}"
    task.status = "committing"
    task.updated_at = datetime.now(timezone.utc)
    await add_event(db, task, "committing", f"Creating branch {branch} and committing {len(changes)} file(s).")
    await db.commit()
    try:
        await github_app.create_branch(token, full_name, branch, task.base_branch)
        result = await github_app.commit_files(
            token, full_name, branch,
            [{"path": c.path, "content": c.new_content or ""} for c in changes],
            message,
        )
    except GitHubError as exc:
        task.status = "approved"
        task.error = f"{exc.code}: {exc.message}"[:2000]
        await add_event(db, task, "commit_failed", exc.message, {"code": exc.code})
        await db.commit()
        _raise(exc)
        raise
    task.commit_sha = result["sha"]
    task.work_branch = branch
    task.commit_idempotency_key = payload.idempotency_key
    task.status = "completed"
    task.completed_at = datetime.now(timezone.utc)
    task.updated_at = task.completed_at
    for change in changes:
        change.status = "committed"
    await add_event(db, task, "committed", f"Committed {len(changes)} file(s) to {branch}.",
                    {"sha": result["sha"], "branch": branch})
    db.add(Notification(
        owner_id=user.id, title="Changes committed", kind="agent_task",
        body=f"Task {task.id[:8]} committed to {full_name}@{branch}.", created_at=datetime.now(timezone.utc),
    ))
    await write_audit(db, actor_id=user.id, action="agent.commit_completed", resource_type="agent_task",
                      resource_id=task.id, details={"repository": full_name, "branch": branch,
                                                    "sha": result["sha"]}, request=request)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


@router.post("/agent/tasks/{task_id}/pull-request", response_model=AgentTaskOut)
async def create_agent_pull_request(
    task_id: str,
    payload: PullRequestIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    rate_limiter.check(f"ghwrite:{user.id}", 10)
    task = await _owned_task(db, task_id, user.id)
    if not settings.enable_github_write:
        raise HTTPException(403, "GitHub write actions are disabled by server configuration")
    if task.pull_request_url:
        return _task_out(task)
    if not task.commit_sha or not task.work_branch:
        raise HTTPException(409, "Commit the approved changes before creating a pull request")
    full_name = await require_repository_access(db, user.id, task.repository_full_name)
    _, token = await require_connection_and_token(db, user.id)
    title = payload.title.strip() or f"Agent task: {task.prompt[:120]}".replace("\n", " ")
    body = payload.body.strip() or (
        f"Created by the OPBRAIN coding agent after explicit user approval.\n\n"
        f"Task: {task.id}\n\nSummary:\n{task.summary}"
    )
    try:
        pr = await github_app.create_pull_request(
            token, full_name, title=title, head=task.work_branch, base=task.base_branch, body=body,
        )
    except GitHubError as exc:
        await add_event(db, task, "pr_failed", exc.message, {"code": exc.code})
        await db.commit()
        _raise(exc)
        raise
    task.pull_request_url = pr.get("url")
    task.pull_request_number = pr.get("number")
    task.pr_idempotency_key = payload.idempotency_key
    task.updated_at = datetime.now(timezone.utc)
    await add_event(db, task, "pull_request_created", f"Pull request #{pr.get('number')} created.",
                    {"url": pr.get("url"), "number": pr.get("number")})
    db.add(Notification(
        owner_id=user.id, title="Pull request created", kind="agent_task",
        body=f"Task {task.id[:8]} opened PR #{pr.get('number')} on {full_name}.",
        created_at=datetime.now(timezone.utc),
    ))
    await write_audit(db, actor_id=user.id, action="agent.pull_request_created", resource_type="agent_task",
                      resource_id=task.id, details={"repository": full_name, "url": pr.get("url")}, request=request)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)
