import base64

import httpx
import pytest
from fastapi import HTTPException

from app.services import repository_indexer as indexer


@pytest.mark.asyncio
async def test_indexer_reads_supported_text_and_skips_secret_binary_and_vendor_files(monkeypatch):
    app_py = "from fastapi import FastAPI\napp = FastAPI()\n"
    readme = "# Demo\nA small public project.\n"
    blobs = {
        "a" * 40: app_py.encode(),
        "b" * 40: readme.encode(),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/example/demo":
            return httpx.Response(200, json={
                "full_name": "example/demo",
                "html_url": "https://github.com/example/demo",
                "private": False,
                "default_branch": "main",
            })
        if path == "/repos/example/demo/commits/main":
            return httpx.Response(200, json={
                "sha": "c" * 40,
                "commit": {"tree": {"sha": "d" * 40}},
            })
        if path == f"/repos/example/demo/git/trees/{'d' * 40}":
            return httpx.Response(200, json={
                "truncated": False,
                "tree": [
                    {"path": "src/app.py", "type": "blob", "mode": "100644", "size": len(app_py), "sha": "a" * 40},
                    {"path": "README.md", "type": "blob", "mode": "100644", "size": len(readme), "sha": "b" * 40},
                    {"path": ".env", "type": "blob", "mode": "100644", "size": 20, "sha": "e" * 40},
                    {"path": "node_modules/lib.js", "type": "blob", "mode": "100644", "size": 20, "sha": "f" * 40},
                    {"path": "logo.png", "type": "blob", "mode": "100644", "size": 20, "sha": "1" * 40},
                    {"path": "id_rsa", "type": "blob", "mode": "100644", "size": 20, "sha": "2" * 40},
                    {"path": "package-lock.json", "type": "blob", "mode": "100644", "size": 20, "sha": "3" * 40},
                ],
            })
        if path.endswith("/git/blobs/" + "a" * 40):
            return httpx.Response(200, json={
                "encoding": "base64",
                "content": base64.b64encode(blobs["a" * 40]).decode(),
            })
        if path.endswith("/git/blobs/" + "b" * 40):
            return httpx.Response(200, json={
                "encoding": "base64",
                "content": base64.b64encode(blobs["b" * 40]).decode(),
            })
        return httpx.Response(404)

    original_client = httpx.AsyncClient

    def fake_client(**kwargs):
        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(indexer.httpx, "AsyncClient", fake_client)
    result = await indexer.index_public_repository("https://github.com/example/demo")

    assert result["commit_sha"] == "c" * 40
    assert result["default_branch"] == "main"
    assert result["file_count"] == 2
    assert result["chunk_count"] >= 2
    assert {item["path"] for item in result["files"]} == {"src/app.py", "README.md"}
    assert result["total_bytes"] == len(app_py.encode()) + len(readme.encode())


@pytest.mark.asyncio
async def test_indexer_rejects_private_and_noncanonical_repository_urls(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "full_name": "example/private",
            "html_url": "https://github.com/example/private",
            "private": True,
            "default_branch": "main",
        })

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        indexer.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(HTTPException) as private_error:
        await indexer.index_public_repository("https://github.com/example/private")
    assert private_error.value.status_code == 403

    for url in (
        "http://github.com/example/demo",
        "https://github.com/user@example.com/demo",
        "https://github.com/example/demo?ref=main",
        "https://github.com/example/demo/tree/main",
        "https://evil.example/example/demo",
    ):
        with pytest.raises(HTTPException) as invalid:
            await indexer.index_public_repository(url)
        assert invalid.value.status_code == 422


def test_chunk_text_preserves_content_with_configured_overlap():
    content = "abcdefghij"
    chunks = indexer.chunk_text(content, chunk_size=6, overlap=2)
    assert chunks == ["abcdef", "efghij"]
    assert "".join([chunks[0], chunks[1][2:]]) == content


def test_indexer_path_filter_excludes_secrets_and_generated_files():
    assert indexer._safe_source_path("src/main.py")
    assert not indexer._safe_source_path(".env")
    assert not indexer._safe_source_path("config/.env.production")
    assert not indexer._safe_source_path("node_modules/pkg/index.js")
    assert not indexer._safe_source_path("keys/id_rsa")
    assert not indexer._safe_source_path("assets/image.png")
    assert not indexer._safe_source_path("package-lock.json")



def test_indexer_redacts_common_secret_material_before_chunking():
    sample = (
        'API_KEY = "very-sensitive-value"\n'
        'ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCDEF\n'
        'AKIAABCDEFGHIJKLMNOP\n'
        '-----BEGIN RSA PRIVATE KEY-----\nsecret-material\n-----END RSA PRIVATE KEY-----\n'
    )
    redacted = indexer._redact_sensitive_content(sample)
    assert "very-sensitive-value" not in redacted
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123456789ABCDEF" not in redacted
    assert "AKIAABCDEFGHIJKLMNOP" not in redacted
    assert "secret-material" not in redacted
    assert "[REDACTED" in redacted
    assert not indexer._safe_source_path("secrets/settings.json")
    assert not indexer._safe_source_path("private/config.yaml")
