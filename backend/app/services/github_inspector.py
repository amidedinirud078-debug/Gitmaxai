import re
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from ..config import settings

_ALLOWED_HOSTS = {"github.com"}


async def inspect_public_repo(raw_url: str) -> dict:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in _ALLOWED_HOSTS
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(422, "Only canonical https://github.com/{owner}/{repo} public repository URLs are accepted")
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) != 2 or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+", p) or p in {".", ".."} for p in parts
    ):
        raise HTTPException(422, "Invalid GitHub repository URL")
    owner, repo = parts
    if parsed.path != f"/{owner}/{repo}":
        raise HTTPException(422, "Repository URL must use the canonical owner/repository path")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "OPBRAIN-AI"}
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        response = await client.get(f"https://api.github.com/repos/{owner}/{repo}", headers=headers)
    if response.status_code == 404:
        raise HTTPException(404, "Repository not found or not public")
    if response.status_code == 403:
        raise HTTPException(429, "GitHub API rate limit reached")
    if response.status_code != 200:
        raise HTTPException(502, "GitHub API request failed")
    data = response.json()
    if data.get("private"):
        raise HTTPException(403, "Private repositories require an explicit authorized GitHub connection")
    return {
        "full_name": data["full_name"],
        "html_url": data["html_url"],
        "default_branch": data["default_branch"],
        "description": data.get("description"),
        "language": data.get("language"),
        "visibility": "public",
        "summary": f"Public repository {data['full_name']} metadata retrieved.",
    }
