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
