from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, ConfigDict


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class LoginIn(RegisterIn):
    pass


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    role: str


class SessionOut(BaseModel):
    id: str
    created_at: datetime
    expires_at: datetime
    refresh_expires_at: datetime
    is_current: bool


class RoleUpdateIn(BaseModel):
    role: Literal["user", "super_admin"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str


class RepositoryAnalyzeIn(BaseModel):
    url: str = Field(min_length=20, max_length=500)


class RepositorySubmissionOut(BaseModel):
    id: int
    url: str
    status: str
    summary: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GitHubOAuthStartOut(BaseModel):
    authorization_url: str


class GitHubConnectionOut(BaseModel):
    connected: bool
    github_login: str | None = None
    scopes: list[str] = Field(default_factory=list)


class GlobalRepositoryIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=200, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GlobalRepositoryOut(BaseModel):
    id: int
    full_name: str
    html_url: str
    default_branch: str
    visibility: str
    description: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RepositoryFileOut(BaseModel):
    id: int
    path: str
    language: str | None
    size: int
    chunk_count: int

    model_config = ConfigDict(from_attributes=True)


class RepositoryIndexOut(BaseModel):
    id: int
    submission_id: int
    commit_sha: str
    default_branch: str
    status: str
    file_count: int
    chunk_count: int
    total_bytes: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RepositoryIndexDetailOut(BaseModel):
    index: RepositoryIndexOut
    files: list[RepositoryFileOut]
    notice: str


class RepositorySearchResultOut(BaseModel):
    path: str
    language: str | None
    chunk_index: int
    excerpt: str


class KnowledgeDocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=50000)
    project_id: int | None = None
    source_type: Literal["manual", "note", "document", "repository"] = "manual"
    source_ref: str | None = Field(default=None, max_length=500)


class KnowledgeDocumentOut(BaseModel):
    id: int
    title: str
    visibility: str
    project_id: int | None
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class KnowledgeSearchResultOut(BaseModel):
    document_id: int
    title: str
    visibility: str
    project_id: int | None
    excerpt: str


class KnowledgeDocumentDetailOut(KnowledgeDocumentOut):
    content: str


# ---------------------------------------------------------------------------
# Platform core schemas
# ---------------------------------------------------------------------------
from typing import Any  # noqa: E402


class UserProfileOut(UserOut):
    email: str
    display_name: str = ""
    status: str = "active"
    created_at: datetime | None = None


class ProfileUpdateIn(BaseModel):
    display_name: str = Field(default="", max_length=120)


class ConversationIn(BaseModel):
    title: str = Field(default="New chat", max_length=200)
    model: str = Field(default="", max_length=120)


class ConversationUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    archived: bool | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    model: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: str
    content: str
    model: str
    status: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    error_code: str | None
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class ChatIn(BaseModel):
    message: str = Field(default="", max_length=12000)
    conversation_id: str | None = None
    model: str | None = None
    project_id: int | None = None
    repository_submission_id: int | None = None
    stream: bool = False
    regenerate: bool = False


class ModelOut(BaseModel):
    id: str
    label: str
    provider: str
    is_default: bool = False


class ModelsOut(BaseModel):
    models: list[ModelOut]
    default_model: str
    provider_configured: bool
    provider: str


class GitHubInstallStartOut(BaseModel):
    authorization_url: str
    configured: bool = True


class UserGitHubStatusOut(BaseModel):
    configured: bool
    connected: bool
    account_login: str | None = None
    installation_id: int | None = None
    repository_count: int = 0


class GitHubRepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    github_repository_id: int
    full_name: str
    default_branch: str
    private: bool
    description: str | None = None
    permissions: str = ""


class AgentTaskIn(BaseModel):
    repository: str = Field(min_length=3, max_length=200)
    branch: str = Field(default="", max_length=200)
    prompt: str = Field(min_length=3, max_length=8000)
    task_type: Literal["edit", "inspect"] = "edit"
    model: str | None = Field(default=None, max_length=120)


class AgentTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    repository_full_name: str
    base_branch: str
    task_type: str
    prompt: str
    model: str
    status: str
    plan: str
    summary: str
    error: str | None
    work_branch: str | None
    commit_sha: str | None
    pull_request_url: str | None
    pull_request_number: int | None
    approved_at: datetime | None
    cancel_requested: bool
    tool_calls: int
    tests_run: bool
    tests_summary: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class AgentTaskEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    message: str
    details: str
    created_at: datetime


class AgentFileChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    path: str
    change_type: str
    diff: str
    additions: int
    deletions: int
    status: str


class AgentTaskDetailOut(AgentTaskOut):
    events: list[AgentTaskEventOut] = Field(default_factory=list)
    file_changes: list[AgentFileChangeOut] = Field(default_factory=list)


class ApprovalIn(BaseModel):
    approve: bool = True
    note: str = Field(default="", max_length=1000)


class CommitIn(BaseModel):
    commit_message: str = Field(default="", max_length=500)
    idempotency_key: str = Field(min_length=8, max_length=120)


class PullRequestIn(BaseModel):
    title: str = Field(default="", max_length=250)
    body: str = Field(default="", max_length=10000)
    idempotency_key: str = Field(min_length=8, max_length=120)


class UsageSummaryOut(BaseModel):
    requests: int
    input_tokens: int
    output_tokens: int
    errors: int
    avg_latency_ms: float
    by_model: list[dict[str, Any]] = Field(default_factory=list)


class SettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    language: str
    theme: str
    email_notifications: bool


class SettingsIn(BaseModel):
    language: Literal["en", "bn"] | None = None
    theme: Literal["dark", "light"] | None = None
    email_notifications: bool | None = None


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[Literal["chat:read", "chat:write", "agent:read"]] = Field(default_factory=lambda: ["chat:read", "chat:write"])
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    rate_limit_per_minute: int = Field(default=30, ge=1, le=600)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    prefix: str
    scopes: str
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    rate_limit_per_minute: int
    created_at: datetime


class ApiKeyCreatedOut(ApiKeyOut):
    plaintext_key: str


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    body: str
    kind: str
    read_at: datetime | None
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor_id: int | None
    action: str
    resource_type: str
    resource_id: str
    details: str
    created_at: datetime
