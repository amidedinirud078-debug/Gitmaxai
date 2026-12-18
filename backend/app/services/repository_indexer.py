import base64
import hashlib
import io
import re
import stat
import zipfile
from urllib.parse import quote, urlparse

import httpx
from fastapi import HTTPException

GITHUB_API = "https://api.github.com"
CODELOAD = "https://codeload.github.com"
MAX_TREE_ENTRIES = 10000
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_FILES = 100
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_CHUNKS = 2000
CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200

_TEXT_EXTENSIONS = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".json": "JSON", ".toml": "TOML", ".yaml": "YAML", ".yml": "YAML",
    ".md": "Markdown", ".mdx": "MDX", ".txt": "Text", ".html": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".sql": "SQL", ".sh": "Shell",
    ".bash": "Shell", ".go": "Go", ".rs": "Rust", ".java": "Java",
    ".kt": "Kotlin", ".swift": "Swift", ".c": "C", ".h": "C/C++",
    ".cc": "C++", ".cpp": "C++", ".hpp": "C++", ".cs": "C#",
    ".php": "PHP", ".rb": "Ruby", ".vue": "Vue", ".svelte": "Svelte",
    ".xml": "XML", ".ini": "INI", ".cfg": "Config", ".gradle": "Gradle",
    ".dockerfile": "Dockerfile", ".tf": "Terraform", ".proto": "Protocol Buffers",
}
_SPECIAL_FILES = {
    "dockerfile": "Dockerfile", "makefile": "Makefile", "justfile": "Just",
    "procfile": "Procfile", "requirements.txt": "Python requirements",
    "pyproject.toml": "TOML", "cargo.toml": "TOML", "go.mod": "Go module",
}
_SKIP_DIRS = {
    ".git", ".next", ".nuxt", ".venv", "venv", "node_modules", "vendor",
    "dist", "build", "coverage", "target", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "bower_components", "out",
}
_SKIP_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "pipfile.lock", "cargo.lock", "composer.lock",
}


def chunk_text(content: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if chunk_size < 1 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")
    chunks = []
    start = 0
    while start < len(content):
        end = min(start + chunk_size, len(content))
        piece = content[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(content):
            break
        start = end - overlap
    return chunks


def _safe_source_path(path: str) -> bool:
    if len(path) > 500:
        return False
    normalized = path.replace("\\", "/")
    parts = normalized.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return False
    if any(part.lower() in _SKIP_DIRS for part in parts):
        return False
    if any(part.lower() in {"secrets", "credentials", "private", "keys"} for part in parts[:-1]):
        return False
    name = parts[-1].lower()
    if name in _SKIP_FILES or name.startswith(".env"):
        return False
    if any(term in name for term in ("secret", "credential", "id_rsa", "private_key")):
        return False
    if name.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        return False
    if name in _SPECIAL_FILES:
        return True
    return "." in name and "." + name.rsplit(".", 1)[-1] in _TEXT_EXTENSIONS


def _redact_sensitive_content(content: str) -> str:
    content = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        "[REDACTED PRIVATE KEY]",
        content,
        flags=re.DOTALL,
    )
    content = re.sub(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b", "[REDACTED GITHUB TOKEN]", content)
    content = re.sub(r"\bAKIA[A-Z0-9]{16}\b", "[REDACTED AWS ACCESS KEY]", content)
    content = re.sub(
        r"""(?i)["']?(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|refresh[_-]?token|private[_-]?key|secret[_-]?key)["']?\s*[:=]\s*["']?[^\r\n]+""",
        "[REDACTED POSSIBLE SECRET ASSIGNMENT]",
        content,
    )
    return content


def _language_for(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    if name in _SPECIAL_FILES:
        return _SPECIAL_FILES[name]
    suffix = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    return _TEXT_EXTENSIONS.get(suffix, "Text")


def _headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "OPBRAIN-AI",
    }


async def _github_get(client: httpx.AsyncClient, url: str) -> dict:
    response = await client.get(url, headers=_headers())
    if response.status_code == 404:
        raise HTTPException(404, "GitHub repository or commit was not found")
    if response.status_code == 403:
        raise HTTPException(429, "GitHub API rate limit or access restriction reached")
    if response.status_code != 200:
        raise HTTPException(502, "GitHub repository metadata retrieval failed")
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(502, "GitHub returned an invalid metadata response") from exc


async def index_public_repository(raw_url: str) -> dict:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https" or parsed.hostname != "github.com"
        or parsed.port not in (None, 443) or parsed.username or parsed.password
        or parsed.query or parsed.fragment
    ):
        raise HTTPException(422, "Only canonical public GitHub repository URLs can be indexed")
    parts = parsed.path.split("/")
    if len(parts) != 3 or parts[0] != "" or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."}
        for part in parts[1:]
    ):
        raise HTTPException(422, "Invalid GitHub repository URL")
    owner, repository = parts[1:]
    if raw_url.rstrip("/") != f"https://github.com/{owner}/{repository}":
        raise HTTPException(422, "Repository URL must use the canonical owner/repository path")

    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        metadata = await _github_get(client, f"{GITHUB_API}/repos/{owner}/{repository}")
        if metadata.get("private"):
            raise HTTPException(403, "Private repositories are not eligible for user workspace indexing")
        branch = metadata.get("default_branch") or "main"
        commit = await _github_get(
            client,
            f"{GITHUB_API}/repos/{owner}/{repository}/commits/{quote(branch, safe='')}",
        )
        commit_sha = commit.get("sha")
        if not commit_sha or not re.fullmatch(r"[0-9a-f]{40}", commit_sha):
            raise HTTPException(502, "GitHub did not return a valid repository commit")

        archive_url = (
            f"{CODELOAD}/{owner}/{repository}/zip/refs/heads/{quote(branch, safe='')}"
        )
        archive_parts = []
        archive_size = 0
        async with client.stream(
            "GET",
            archive_url,
            headers={"User-Agent": "OPBRAIN-AI", "Accept": "application/zip"},
        ) as archive_response:
            if archive_response.status_code == 404:
                raise HTTPException(404, "GitHub source archive was not found")
            if archive_response.status_code == 403:
                raise HTTPException(429, "GitHub source archive request was rate limited")
            if archive_response.status_code != 200:
                raise HTTPException(502, "GitHub source archive download failed")
            declared_size = archive_response.headers.get("content-length")
            if declared_size and declared_size.isdigit() and int(declared_size) > MAX_ARCHIVE_BYTES:
                raise HTTPException(413, "Compressed repository archive exceeds the indexing limit")
            async for part in archive_response.aiter_bytes():
                archive_size += len(part)
                if archive_size > MAX_ARCHIVE_BYTES:
                    raise HTTPException(413, "Compressed repository archive exceeds the indexing limit")
                archive_parts.append(part)

        try:
            archive = zipfile.ZipFile(io.BytesIO(b"".join(archive_parts)))
            entries = archive.infolist()
        except (zipfile.BadZipFile, OSError) as exc:
            raise HTTPException(502, "GitHub returned an invalid source archive") from exc
        if len(entries) > MAX_TREE_ENTRIES:
            raise HTTPException(413, "Repository contains too many archive entries")

        indexed_files = []
        total_bytes = 0
        total_chunks = 0
        seen_paths = set()
        for entry in entries:
            if len(indexed_files) >= MAX_FILES:
                break
            if entry.is_dir() or stat.S_ISLNK(entry.external_attr >> 16):
                continue
            path_parts = entry.filename.split("/")
            if len(path_parts) < 2:
                continue
            relative_path = "/".join(path_parts[1:])
            if relative_path in seen_paths or not _safe_source_path(relative_path):
                continue
            if entry.file_size > MAX_FILE_BYTES:
                continue
            if total_bytes + entry.file_size > MAX_TOTAL_BYTES or total_chunks >= MAX_CHUNKS:
                break
            seen_paths.add(relative_path)
            try:
                with archive.open(entry) as source_stream:
                    raw = source_stream.read(MAX_FILE_BYTES + 1)
                if len(raw) > MAX_FILE_BYTES or total_bytes + len(raw) > MAX_TOTAL_BYTES:
                    continue
                content = raw.decode("utf-8")
            except (ValueError, UnicodeDecodeError, RuntimeError, zipfile.BadZipFile):
                continue
            if "\x00" in content:
                continue
            content = _redact_sensitive_content(content)
            chunks = chunk_text(content)[: MAX_CHUNKS - total_chunks]
            if not chunks:
                continue
            blob_sha = hashlib.sha1(
                b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw
            ).hexdigest()
            indexed_files.append({
                "path": relative_path,
                "sha": blob_sha,
                "size": len(raw),
                "language": _language_for(relative_path),
                "chunks": chunks,
            })
            total_bytes += len(raw)
            total_chunks += len(chunks)

    if not indexed_files:
        raise HTTPException(422, "No supported text source files were found within indexing limits")
    return {
        "full_name": metadata["full_name"],
        "html_url": metadata["html_url"],
        "default_branch": branch,
        "commit_sha": commit_sha,
        "files": indexed_files,
        "file_count": len(indexed_files),
        "chunk_count": total_chunks,
        "total_bytes": total_bytes,
        "limits": {
            "max_archive_bytes": MAX_ARCHIVE_BYTES,
            "max_files": MAX_FILES,
            "max_file_bytes": MAX_FILE_BYTES,
            "max_total_bytes": MAX_TOTAL_BYTES,
            "max_chunks": MAX_CHUNKS,
        },
    }
