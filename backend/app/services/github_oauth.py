import re
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from ..config import settings

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_API_URL = "https://api.github.com"


def new_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def authorization_url(state: str) -> str:
    if not settings.github_client_id or not settings.github_client_secret or not settings.github_redirect_uri:
        raise HTTPException(503, "GitHub OAuth is not configured by the Super Admin")
    if settings.app_env.lower() in {"production", "prod"} and not settings.github_redirect_uri.startswith("https://"):
        raise HTTPException(503, "Production GitHub OAuth redirect URI must use HTTPS")
    return GITHUB_AUTHORIZE_URL + "?" + urlencode({
        "client_id": settings.github_client_id,
        "redirect_uri": settings.github_redirect_uri,
        "scope": "repo read:user",
        "state": state,
    })


async def exchange_code(code: str) -> dict:
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(503, "GitHub OAuth is not configured")
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.post(
            GITHUB_TOKEN_URL,
            headers={"Accept": "application/json", "User-Agent": "OPBRAIN-AI"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": settings.github_redirect_uri,
            },
        )
    if response.status_code != 200:
        raise HTTPException(502, "GitHub OAuth token exchange failed")
    payload = response.json()
    if payload.get("error") or not payload.get("access_token"):
        raise HTTPException(400, "GitHub OAuth authorization was not completed")
    return payload


async def github_user(access_token: str) -> dict:
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.get(
            f"{GITHUB_API_URL}/user",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {access_token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "OPBRAIN-AI",
            },
        )
    if response.status_code != 200:
        raise HTTPException(502, "Unable to verify the connected GitHub account")
    data = response.json()
    if not data.get("login") or not data.get("id"):
        raise HTTPException(502, "GitHub returned an incomplete account profile")
    return data


async def get_repository(full_name: str, access_token: str) -> dict:
    parts = full_name.split("/")
    if len(parts) != 2 or any(not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."} for part in parts):
        raise HTTPException(422, "Repository must use owner/repository format")
    owner, repo = parts
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.get(
            f"{GITHUB_API_URL}/repos/{owner}/{repo}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {access_token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "OPBRAIN-AI",
            },
        )
    if response.status_code == 404:
        raise HTTPException(404, "Repository not found or not accessible to the connected GitHub account")
    if response.status_code == 403:
        raise HTTPException(403, "GitHub denied repository access or rate limit was reached")
    if response.status_code != 200:
        raise HTTPException(502, "GitHub repository lookup failed")
    data = response.json()
    if data.get("full_name", "").lower() != full_name.lower():
        raise HTTPException(502, "GitHub returned a different repository")
    return data


async def revoke_token(access_token: str) -> None:
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(503, "GitHub OAuth client credentials are required to revoke the token")
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.request(
            "DELETE",
            f"https://api.github.com/applications/{settings.github_client_id}/grant",
            auth=(settings.github_client_id, settings.github_client_secret),
            json={"access_token": access_token},
            headers={"Accept": "application/vnd.github+json", "User-Agent": "OPBRAIN-AI"},
        )
    if response.status_code not in (204, 404):
        raise HTTPException(502, "GitHub token revocation failed; local connection was retained")
