import pytest

from backend.app.services.ai_provider import (
    OpenAICompatibleProvider,
    ProviderConfig,
    ProviderError,
    detect_task,
)


def test_detect_task_routes_code_and_reasoning():
    assert detect_task("Please debug this Python traceback") == "code"
    assert detect_task("Compare these architecture options step by step") == "reasoning"
    assert detect_task("Hello, how are you?") == "general"


def test_paid_provider_is_disabled_by_default(monkeypatch):
    from backend.app.services import ai_provider

    monkeypatch.setattr(ai_provider.settings, "ai_routing_allow_paid", False)
    router = OpenAICompatibleProvider([
        ProviderConfig("paid", "https://example.test/v1", "model", kind="paid", api_key="secret")
    ])
    assert router.available is False


def test_local_provider_does_not_require_api_key():
    router = OpenAICompatibleProvider([
        ProviderConfig("ollama", "http://localhost:11434/v1", "qwen", kind="local")
    ])
    assert router.available is True


@pytest.mark.asyncio
async def test_router_falls_back_after_primary_provider_failure(monkeypatch):
    providers = [
        ProviderConfig("primary", "https://primary.test/v1", "model-a", api_key="key-a", priority=1),
        ProviderConfig("backup", "https://backup.test/v1", "model-b", api_key="key-b", priority=2),
    ]
    router = OpenAICompatibleProvider(providers)
    calls = []

    async def fake_request(provider, prompt):
        calls.append(provider.id)
        if provider.id == "primary":
            raise ProviderError("simulated provider outage")
        return "backup response"

    monkeypatch.setattr(router, "_request", fake_request)
    result = await router.complete_with_metadata("hello")

    assert result.content == "backup response"
    assert result.provider_id == "backup"
    assert calls == ["primary", "backup"]
    assert router.last_failures[0]["provider"] == "primary"


@pytest.mark.asyncio
async def test_router_reports_failure_when_all_providers_fail(monkeypatch):
    router = OpenAICompatibleProvider([
        ProviderConfig("only", "https://provider.test/v1", "model", api_key="key")
    ])

    async def fail_request(provider, prompt):
        raise ProviderError("offline")

    monkeypatch.setattr(router, "_request", fail_request)
    with pytest.raises(ProviderError, match="All eligible"):
        await router.complete("hello")


def test_task_specific_provider_is_prioritized():
    router = OpenAICompatibleProvider([
        ProviderConfig("general", "https://a.test/v1", "a", api_key="a", priority=1, tasks=("general",)),
        ProviderConfig("coder", "https://b.test/v1", "b", api_key="b", priority=50, tasks=("code",)),
    ])
    assert router._ordered("code")[0].id == "coder"
