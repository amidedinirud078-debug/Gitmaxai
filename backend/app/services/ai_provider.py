"""Free-first AI provider routing with OpenAI-compatible API and local model support."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    base_url: str
    model: str
    kind: str = "free"
    api_key: str = ""
    priority: int = 100
    enabled: bool = True
    timeout_seconds: float = 45.0
    max_retries: int = 0
    tasks: tuple[str, ...] = ()
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ProviderResult:
    content: str
    provider_id: str
    model: str
    attempts: int


class ProviderError(RuntimeError):
    """A provider failed or no eligible provider is available."""


def _load_provider_configs() -> list[ProviderConfig]:
    configs: list[ProviderConfig] = []
    raw = settings.ai_providers_json.strip()
    if raw:
        try:
            values = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("AI_PROVIDERS_JSON must contain valid JSON") from exc
        if not isinstance(values, list):
            raise RuntimeError("AI_PROVIDERS_JSON must be a JSON array")
        for item in values:
            if not isinstance(item, dict):
                raise RuntimeError("Each AI provider configuration must be an object")
            provider_id = str(item.get("id", "")).strip()
            base_url = str(item.get("base_url", "")).strip().rstrip("/")
            model = str(item.get("model", "")).strip()
            kind = str(item.get("kind", "free")).strip().lower()
            if not provider_id or not base_url or not model:
                raise RuntimeError("Each AI provider requires id, base_url and model")
            if kind not in {"local", "free", "paid"}:
                raise RuntimeError(f"Unsupported provider kind for {provider_id}")
            key_env = str(item.get("api_key_env", "")).strip()
            api_key = os.getenv(key_env, "") if key_env else str(item.get("api_key", ""))
            tasks_value = item.get("tasks", [])
            if not isinstance(tasks_value, list):
                raise RuntimeError(f"Provider tasks must be an array for {provider_id}")
            headers = item.get("headers", {})
            if not isinstance(headers, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in headers.items()):
                raise RuntimeError(f"Provider headers must be string values for {provider_id}")
            configs.append(ProviderConfig(
                id=provider_id, base_url=base_url, model=model, kind=kind,
                api_key=api_key, priority=max(0, int(item.get("priority", 100))),
                enabled=bool(item.get("enabled", True)),
                timeout_seconds=min(120.0, max(1.0, float(item.get("timeout_seconds", 45)))),
                max_retries=min(2, max(0, int(item.get("max_retries", 0)))),
                tasks=tuple(str(task).lower() for task in tasks_value), headers=headers,
            ))

    elif settings.ai_base_url and settings.ai_model:
        configs.append(ProviderConfig(
            id="legacy-openai-compatible", base_url=settings.ai_base_url.rstrip("/"),
            model=settings.ai_model, kind="paid", api_key=settings.ai_api_key,
            priority=100, enabled=True, timeout_seconds=60, max_retries=0,
        ))

    ids = [item.id for item in configs]
    if len(ids) != len(set(ids)):
        raise RuntimeError("AI provider IDs must be unique")
    return configs


def detect_task(prompt: str) -> str:
    text = prompt.lower()
    code_terms = (chr(96) * 3, "stack trace", "traceback", "debug", "write code",
                  "function ", "class ", "python", "typescript", "javascript", "sql", "repository")
    reasoning_terms = ("compare", "analyze", "reason", "architecture", "design a system",
                       "step by step", "trade-off", "tradeoff")
    if any(term in text for term in code_terms):
        return "code"
    if any(term in text for term in reasoning_terms):
        return "reasoning"
    return "general"


class OpenAICompatibleProvider:
    """Router retaining the original complete(prompt) adapter interface."""

    def __init__(self, providers: list[ProviderConfig] | None = None):
        self.providers = providers if providers is not None else _load_provider_configs()
        self.last_result: ProviderResult | None = None
        self.last_failures: list[dict[str, str]] = []

    @property
    def available(self) -> bool:
        return any(self._eligible(item) for item in self.providers)

    def _eligible(self, provider: ProviderConfig) -> bool:
        if not provider.enabled:
            return False
        if provider.kind == "paid" and not settings.ai_routing_allow_paid:
            return False
        if provider.kind != "local" and not provider.api_key:
            return False
        return bool(provider.base_url and provider.model)

    def _ordered(self, task: str) -> list[ProviderConfig]:
        candidates = [item for item in self.providers if self._eligible(item)]
        return sorted(candidates, key=lambda item: (
            0 if task in item.tasks else (1 if item.tasks else 2),
            item.priority, 0 if item.kind == "local" else 1, item.id,
        ))

    async def _request(self, provider: ProviderConfig, prompt: str) -> str:
        headers = {"Content-Type": "application/json", **provider.headers}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        body = {
            "model": provider.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=httpx.Timeout(provider.timeout_seconds)) as client:
            response = await client.post(
                provider.base_url + "/chat/completions", headers=headers, json=body
            )
            response.raise_for_status()
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Provider returned an invalid chat-completions response") from exc
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("Provider returned an empty response")
        return content

    async def complete_with_metadata(self, prompt: str) -> ProviderResult:
        ordered = self._ordered(detect_task(prompt))
        self.last_failures = []
        if not ordered:
            raise ProviderError("No eligible AI provider is configured. Configure a free API or local model.")

        for provider in ordered:
            for attempt in range(provider.max_retries + 1):
                try:
                    content = await self._request(provider, prompt)
                    result = ProviderResult(content, provider.id, provider.model, attempt + 1)
                    self.last_result = result
                    return result
                except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, ProviderError) as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    self.last_failures.append({
                        "provider": provider.id,
                        "error": type(exc).__name__,
                        "status": str(status) if status else "",
                    })
                    logger.warning("AI provider %s failed (%s); considering fallback",
                                   provider.id, type(exc).__name__)
                    if status in {400, 404, 422}:
                        break
                    if attempt < provider.max_retries:
                        await asyncio.sleep(min(0.25 * (2 ** attempt), 1.0))
        raise ProviderError("All eligible AI providers failed; no response was generated.")

    async def complete(self, prompt: str) -> str:
        return (await self.complete_with_metadata(prompt)).content


def get_ai_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider()
