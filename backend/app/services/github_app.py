"""GitHub App integration for per-user, least-privilege repository access.

- App JWT signs short-lived installation tokens (kept server-side, encrypted at rest).
- Only metadata/content read and the minimum write calls for approved commits/PRs.
- Pagination, rate-limit handling and webhook HMAC verification are included.
"""
import base64
import hashlib
import hmac
import re
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from ..config import settings

API = "https://api.github.com"
MAX_PAGINATION_PAGES = 10
MAX_FILE_BYTES = 512 * 1024  # 512 KiB for read into agent context
_TOKEN_CACHE: dict[int, tuple[str, float]] = {}

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")

BLOCKED_PATH_PARTS = {"secrets", "credentials", ".git", "private", "keys"}
BLOCKED_FILENAMES = {"id_rsa", "id_ed25519", "id_dsa", "id_ecdsa"}


class GitHubError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after


def validate_repo_full_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split("/")
    if len(parts) != 2 or any(not _SAFE_SEGMENT.match(p) or p in {".", ".."} for p in parts):
        raise GitHubError("invalid_repository", "Repository must use owner/repository format", 422)
    return parts[0], parts[1]


def validate_repo_path(path: str) -> str:
    if not path or len(path) > 500 or "\x00" in path:
        raise GitHubError("invalid_path", "Invalid file path", 422)
    normalized = path.replace("\\", "/").lstrip("/")
    parts = normalized.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise GitHubError("invalid_path", "Path traversal is not allowed", 422)
    if any(part.lower() in BLOCKED_PATH_PARTS for part in parts[:-1]):
        raise GitHubError("blocked_path", "Access to sensitive directories is blocked", 403)
    name = parts[-1].lower()
    if name.startswith(".env") or name in BLOCKED_FILENAMES or any(
        term in name for term in ("secret", "credential", "private_key", "id_rsa")
    ) or name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        raise GitHubError("blocked_path", "Access to secret or credential files is blocked", 403)
    return normalized


def _private_key() -> str:
    key = settings.github_private_key.strip()
    if "\\n" in key and "\n" not in key:
        key = key.replace("\\n", "\n")
    return key


def create_app_jwt(now: float | None = None) -> str:
    if not settings.github_app_id or not settings.github_private_key:
        raise GitHubError("github_not_configured", "GitHub App is not configured", 503)
    timestamp = int(now if now is not None else time.time())
    payload = {"iat": timestamp - 60, "exp": timestamp + 540, "iss": settings.github_app_id}
    try:
        return jwt.encode(payload, _private_key(), algorithm="RS256")
    except Exception as exc:  # noqa: BLE001 - invalid key must not leak details
        raise GitHubError("github_not_configured", "GitHub App private key is invalid", 503) from exc


def installation_install_url(state: str) -> str:
    if not settings.github_app_slug:
        raise GitHubError("github_not_configured", "GitHub App slug is not configured", 503)
    base = f"https://github.com/apps/{settings.github_app_slug}/installations/new"
    return base + "?" + urlencode({"state": state})


def _headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "OPBRAIN-AI",
    }


async def _request(method: str, path_or_url: str, token: str, *, json_body: Any = None,
                   params: dict | None = None) -> httpx.Response:
    url = path_or_url if path_or_url.startswith("https://") else API + path_or_url
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.request(method, url, headers=_headers(token), json=json_body, params=params)
    except httpx.TimeoutException as exc:
        raise GitHubError("github_timeout", "GitHub request timed out", 504) from exc
    except httpx.HTTPError as exc:
        raise GitHubError("github_unavailable", "GitHub connection failed", 502) from exc
    if response.status_code in {403, 429}:
        remaining = response.headers.get("x-ratelimit-remaining")
        retry_after = response.headers.get("retry-after")
        if (remaining == "0" or response.status_code == 429) and retry_after:
            try:
                seconds = min(int(retry_after), 120)
            except ValueError:
                seconds = 60
            raise GitHubError("github_rate_limited", "GitHub rate limit reached; retry later", 429, seconds)
        if remaining == "0":
            raise GitHubError("github_rate_limited", "GitHub rate limit reached; retry later", 429, 60)
        if response.status_code == 429:
            raise GitHubError("github_rate_limited", "GitHub secondary rate limit reached; retry later", 429, 60)
    if response.status_code == 401:
        raise GitHubError("github_auth_failed", "GitHub authorization is invalid or expired", 401)
    if response.status_code == 404:
        raise GitHubError("github_not_found", "GitHub resource not found or not accessible", 404)
    if response.status_code == 422:
        raise GitHubError("github_validation_failed", "GitHub rejected the request", 422)
    if response.status_code >= 400:
        raise GitHubError("github_error", "GitHub API request failed", 502)
    return response


async def _get_paginated(path: str, token: str, *, params: dict | None = None) -> list[dict]:
    items: list[dict] = []
    url = API + path
    query = dict(params or {})
    query.setdefault("per_page", 100)
    for _ in range(MAX_PAGINATION_PAGES):
        response = await _request("GET", url, token, params=query if url.startswith(API + path) else None)
        data = response.json()
        if isinstance(data, list):
            items.extend(data)
        link = response.headers.get("link", "")
        next_url = None
        for part in link.split(","):
            if 'rel="next"' in part:
                next_url = part.split(";")[0].strip().strip("<>")
        if not next_url:
            break
        url = next_url
    return items


async def get_installation_token(installation_id: int, *, force_refresh: bool = False) -> str:
    cached = _TOKEN_CACHE.get(installation_id)
    if cached and not force_refresh and cached[1] > time.time() + 60:
        return cached[0]
    app_token = create_app_jwt()
    response = await _request("POST", f"/app/installations/{int(installation_id)}/access_tokens", app_token, json_body={})
    data = response.json()
    token = data.get("token")
    if not token:
        raise GitHubError("github_auth_failed", "GitHub did not return an installation token", 502)
    _TOKEN_CACHE[installation_id] = (token, time.time() + 50 * 60)
    return token


def clear_installation_token_cache(installation_id: int | None = None) -> None:
    if installation_id is None:
        _TOKEN_CACHE.clear()
    else:
        _TOKEN_CACHE.pop(installation_id, None)


async def get_installation(installation_id: int) -> dict:
    response = await _request("GET", f"/app/installations/{int(installation_id)}", create_app_jwt())
    return response.json()


async def list_installation_repositories(token: str) -> list[dict]:
    data = await _request("GET", "/installation/repositories", token, params={"per_page": 100})
    payload = data.json()
    repositories = list(payload.get("repositories") or [])
    # installation/repositories returns a total_count; follow pages if needed.
    total = int(payload.get("total_count") or 0)
    page = 2
    while len(repositories) < total and page <= MAX_PAGINATION_PAGES:
        more = await _request("GET", "/installation/repositories", token, params={"per_page": 100, "page": page})
        batch = more.json().get("repositories") or []
        if not batch:
            break
        repositories.extend(batch)
        page += 1
    return repositories


async def get_repository(token: str, full_name: str) -> dict:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("GET", f"/repos/{owner}/{repo}", token)
    data = response.json()
    if str(data.get("full_name", "")).lower() != full_name.lower():
        raise GitHubError("github_error", "GitHub returned a different repository", 502)
    return data


async def list_branches(token: str, full_name: str) -> list[dict]:
    owner, repo = validate_repo_full_name(full_name)
    return await _get_paginated(f"/repos/{owner}/{repo}/branches", token)


async def get_branch(token: str, full_name: str, branch: str) -> dict:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("GET", f"/repos/{owner}/{repo}/branches/{branch}", token)
    return response.json()


async def get_tree(token: str, full_name: str, ref: str, *, recursive: bool = True) -> dict:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("GET", f"/repos/{owner}/{repo}/git/trees/{ref}", token,
                              params={"recursive": "1" if recursive else None})
    data = response.json()
    return {"sha": data.get("sha", ""), "tree": data.get("tree") or [], "truncated": bool(data.get("truncated"))}


async def read_file(token: str, full_name: str, path: str, ref: str | None = None) -> dict:
    owner, repo = validate_repo_full_name(full_name)
    safe_path = validate_repo_path(path)
    params = {"ref": ref} if ref else None
    response = await _request("GET", f"/repos/{owner}/{repo}/contents/{safe_path}", token, params=params)
    data = response.json()
    if isinstance(data, list):
        raise GitHubError("invalid_path", "Path is a directory", 422)
    if data.get("type") != "file":
        raise GitHubError("invalid_path", "Path is not a file", 422)
    if int(data.get("size") or 0) > MAX_FILE_BYTES:
        raise GitHubError("file_too_large", "File exceeds the readable size limit", 413)
    encoded = data.get("content") or ""
    try:
        raw = base64.b64decode(encoded, validate=False)
    except (ValueError, TypeError) as exc:
        raise GitHubError("github_error", "GitHub returned invalid file content", 502) from exc
    if len(raw) > MAX_FILE_BYTES or b"\x00" in raw:
        raise GitHubError("file_too_large", "Binary or oversized files are not readable as text", 413)
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GitHubError("file_too_large", "File is not valid UTF-8 text", 415) from exc
    return {"path": data.get("path") or safe_path, "sha": data.get("sha", ""), "size": len(raw), "content": content}


async def search_code(token: str, full_name: str, query: str) -> list[dict]:
    owner, repo = validate_repo_full_name(full_name)
    terms = re.sub(r"[^\w\s.-]", " ", query).strip()
    if not terms:
        return []
    response = await _request("GET", "/search/code", token, params={"q": f"{terms} repo:{owner}/{repo}", "per_page": 20})
    items = response.json().get("items") or []
    return [{"path": item.get("path", ""), "sha": item.get("sha", "")} for item in items if item.get("path")]


async def create_branch(token: str, full_name: str, new_branch: str, from_branch: str) -> dict:
    owner, repo = validate_repo_full_name(full_name)
    if not _SAFE_SEGMENT.match(new_branch.replace("/", "-")):
        raise GitHubError("invalid_branch", "Invalid branch name", 422)
    ref = await _request("GET", f"/repos/{owner}/{repo}/git/ref/heads/{from_branch}", token)
    sha = ref.json()["object"]["sha"]
    try:
        created = await _request("POST", f"/repos/{owner}/{repo}/git/refs", token,
                                 json_body={"ref": f"refs/heads/{new_branch}", "sha": sha})
        return created.json()
    except GitHubError as exc:
        if exc.code == "github_validation_failed":
            # Branch may already exist; return the existing ref.
            existing_ref = await _request("GET", f"/repos/{owner}/{repo}/git/ref/heads/{new_branch}", token)
            return existing_ref.json()
        raise


async def commit_files(token: str, full_name: str, branch: str, files: list[dict], message: str) -> dict:
    """Commit file contents to an existing branch using the Git Data API.

    files: [{"path": "src/a.py", "content": "..."}]
    """
    owner, repo = validate_repo_full_name(full_name)
    if not files:
        raise GitHubError("invalid_request", "No file changes to commit", 422)
    if len(files) > 50:
        raise GitHubError("invalid_request", "Too many files in a single commit", 422)
    ref = await _request("GET", f"/repos/{owner}/{repo}/git/ref/heads/{branch}", token)
    head_sha = ref.json()["object"]["sha"]
    commit = await _request("GET", f"/repos/{owner}/{repo}/git/commits/{head_sha}", token)
    base_tree = commit.json()["tree"]["sha"]
    tree_entries = []
    for item in files:
        safe_path = validate_repo_path(item["path"])
        content = item.get("content") or ""
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise GitHubError("file_too_large", f"File {safe_path} exceeds commit size limit", 413)
        blob = await _request("POST", f"/repos/{owner}/{repo}/git/blobs", token,
                              json_body={"content": content, "encoding": "utf-8"})
        tree_entries.append({"path": safe_path, "mode": "100644", "type": "blob", "sha": blob.json()["sha"]})
    tree = await _request("POST", f"/repos/{owner}/{repo}/git/trees", token,
                          json_body={"base_tree": base_tree, "tree": tree_entries})
    new_commit = await _request("POST", f"/repos/{owner}/{repo}/git/commits", token,
                                json_body={"message": message, "tree": tree.json()["sha"], "parents": [head_sha]})
    new_sha = new_commit.json()["sha"]
    await _request("PATCH", f"/repos/{owner}/{repo}/git/refs/heads/{branch}", token,
                   json_body={"sha": new_sha, "force": False})
    return {"sha": new_sha, "branch": branch, "files": [item["path"] for item in files]}


async def create_pull_request(token: str, full_name: str, *, title: str, head: str, base: str, body: str = "") -> dict:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("POST", f"/repos/{owner}/{repo}/pulls", token, json_body={
        "title": title[:250], "head": head, "base": base, "body": body[:60000],
    })
    data = response.json()
    return {"number": data.get("number"), "url": data.get("html_url"), "title": data.get("title")}


async def list_pull_requests(token: str, full_name: str, state: str = "open") -> list[dict]:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("GET", f"/repos/{owner}/{repo}/pulls", token, params={"state": state, "per_page": 50})
    return [
        {"number": pr.get("number"), "title": pr.get("title"), "state": pr.get("state"),
         "url": pr.get("html_url"), "head": (pr.get("head") or {}).get("ref")}
        for pr in response.json()
    ]


async def create_issue(token: str, full_name: str, *, title: str, body: str = "") -> dict:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("POST", f"/repos/{owner}/{repo}/issues", token,
                              json_body={"title": title[:250], "body": body[:60000]})
    data = response.json()
    return {"number": data.get("number"), "url": data.get("html_url")}


async def list_issues(token: str, full_name: str, state: str = "open") -> list[dict]:
    owner, repo = validate_repo_full_name(full_name)
    response = await _request("GET", f"/repos/{owner}/{repo}/issues", token, params={"state": state, "per_page": 50})
    return [
        {"number": item.get("number"), "title": item.get("title"), "state": item.get("state"),
         "url": item.get("html_url")}
        for item in response.json() if "pull_request" not in item
    ]


def verify_webhook_signature(payload: bytes, signature_header: str | None) -> bool:
    if not signature_header or not settings.github_webhook_secret:
        return False
    expected = "sha256=" + hmac.new(settings.github_webhook_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def installation_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
