"""AI provider adapter layer and model gateway.

Provider-specific code is isolated here. Chat UI and agent orchestration only
depend on the AIProvider interface. Secrets never leave the server.
"""
import asyncio
import ipaddress
import json
import socket
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncIterator, Literal
from urllib.parse import urlparse

import httpx

from ..config import settings


class ProviderError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


@dataclass
class ProviderResult:
    content: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    raw_usage: dict = field(default_factory=dict)


def validate_outbound_endpoint(url: str) -> str:
    """SSRF guard for configurable model endpoints."""
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ProviderError("invalid_endpoint", "AI endpoint must be a valid URL", 503)
    if settings.is_production and parsed.scheme != "https":
        raise ProviderError("invalid_endpoint", "AI endpoint must use HTTPS in production", 503)
    if parsed.username or parsed.password:
        raise ProviderError("invalid_endpoint", "AI endpoint must not contain credentials", 503)
    hostname = parsed.hostname.lower()
    if settings.ai_allow_private_endpoints:
        return url
    if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith(".internal") or hostname.endswith(".local"):
        raise ProviderError("blocked_endpoint", "AI endpoint must not point to a private or metadata host", 503)
    try:
        literal = ipaddress.ip_address(hostname)
        addresses = [literal]
    except ValueError:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
        except (socket.gaierror, ValueError):
            raise ProviderError("invalid_endpoint", "AI endpoint hostname could not be resolved", 503)
    for address in addresses:
        if (address.is_private or address.is_loopback or address.is_link_local or address.is_multicast
                or address.is_reserved or address.is_unspecified):
            raise ProviderError("blocked_endpoint", "AI endpoint must not resolve to a private or metadata address", 503)
    return url


class AIProvider(ABC):
    name: str = "base"

    @property
    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def list_models(self) -> list[dict]:
        ...

    @abstractmethod
    async def chat_completion(self, messages: list[dict], model: str, **kwargs) -> ProviderResult:
        ...

    @abstractmethod
    def stream_chat_completion(self, messages: list[dict], model: str, **kwargs) -> AsyncIterator[str]:
        ...

    @abstractmethod
    async def health_check(self) -> bool:
        ...


class OpenAICompatibleProvider(AIProvider):
    """OpenAI-compatible /chat/completions adapter (hosted API, vLLM, llama.cpp)."""

    name = settings.ai_default_provider or "openai-compatible"

    @property
    def available(self) -> bool:
        return bool(settings.gateway_base_url and settings.gateway_api_key and settings.configured_models)

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {settings.gateway_api_key}",
            "Content-Type": "application/json",
            "User-Agent": "OPBRAIN-AI",
        }

    def list_models(self) -> list[dict]:
        return settings.configured_models

    def _url(self) -> str:
        base = validate_outbound_endpoint(settings.gateway_base_url)
        return base + "/chat/completions"

    async def chat_completion(self, messages: list[dict], model: str, *, temperature: float = 0.2,
                              max_tokens: int | None = None) -> ProviderResult:
        if not self.available:
            raise ProviderError("provider_unavailable", "AI provider is not configured", 503)
        body: dict = {"model": model, "messages": messages, "temperature": temperature, "stream": False}
        if max_tokens:
            body["max_tokens"] = max_tokens
        last_error: ProviderError | None = None
        for attempt in range(settings.ai_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=settings.ai_request_timeout_seconds, follow_redirects=False) as client:
                    response = await client.post(self._url(), headers=self._headers(), json=body)
                if response.status_code == 429:
                    raise ProviderError("rate_limited", "AI provider rate limit reached", 429)
                if response.status_code in {401, 403}:
                    raise ProviderError("provider_auth_error", "AI provider rejected the server credentials", 502)
                if response.status_code >= 500:
                    raise ProviderError("provider_unavailable", "AI provider is temporarily unavailable", 502)
                if response.status_code >= 400:
                    raise ProviderError("invalid_request", "AI provider rejected the request", 400)
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    raise ProviderError("provider_unavailable", "AI provider returned no choices", 502)
                content = (choices[0].get("message") or {}).get("content") or ""
                usage = data.get("usage") or {}
                prompt_text = "\n".join(str(m.get("content", "")) for m in messages)
                return ProviderResult(
                    content=content,
                    model=data.get("model") or model,
                    input_tokens=int(usage.get("prompt_tokens") or estimate_tokens(prompt_text)),
                    output_tokens=int(usage.get("completion_tokens") or estimate_tokens(content)),
                    raw_usage=usage,
                )
            except httpx.TimeoutException:
                last_error = ProviderError("timeout", "AI provider request timed out", 504)
            except httpx.HTTPError:
                last_error = ProviderError("provider_unavailable", "AI provider connection failed", 502)
            except ValueError:
                last_error = ProviderError("provider_unavailable", "AI provider returned an invalid response", 502)
            if attempt < settings.ai_max_retries:
                await asyncio.sleep(0.25 * (attempt + 1))
        raise last_error or ProviderError("provider_unavailable", "AI provider request failed", 502)

    async def stream_chat_completion(self, messages: list[dict], model: str, *, temperature: float = 0.2,
                                     max_tokens: int | None = None) -> AsyncIterator[dict]:
        """Yield dict events: {'delta': str} and finally {'done': True, 'usage': {...}, 'model': str}."""
        if not self.available:
            raise ProviderError("provider_unavailable", "AI provider is not configured", 503)
        body: dict = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        if max_tokens:
            body["max_tokens"] = max_tokens
        timeout = httpx.Timeout(settings.ai_request_timeout_seconds, connect=10)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                async with client.stream("POST", self._url(), headers=self._headers(), json=body) as response:
                    if response.status_code == 429:
                        raise ProviderError("rate_limited", "AI provider rate limit reached", 429)
                    if response.status_code in {401, 403}:
                        raise ProviderError("provider_auth_error", "AI provider rejected the server credentials", 502)
                    if response.status_code >= 500:
                        raise ProviderError("provider_unavailable", "AI provider is temporarily unavailable", 502)
                    if response.status_code >= 400:
                        raise ProviderError("invalid_request", "AI provider rejected the request", 400)
                    usage: dict = {}
                    observed_model = model
                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            chunk = json.loads(payload)
                        except ValueError:
                            continue
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        if chunk.get("model"):
                            observed_model = chunk["model"]
                        for choice in chunk.get("choices") or []:
                            delta = (choice.get("delta") or {}).get("content")
                            if delta:
                                yield {"delta": delta}
                    yield {"done": True, "usage": usage, "model": observed_model}
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", "AI provider request timed out", 504) from exc
        except httpx.HTTPError as exc:
            raise ProviderError("provider_unavailable", "AI provider connection failed", 502) from exc

    async def health_check(self) -> bool:
        if not self.available:
            return False
        try:
            validate_outbound_endpoint(settings.gateway_base_url)
            return True
        except ProviderError:
            return False


def get_ai_provider() -> AIProvider:
    return OpenAICompatibleProvider()


async def generate_patch_json(messages: list[dict], model: str) -> ProviderResult:
    return await get_ai_provider().chat_completion(messages, model, temperature=0.0, max_tokens=4096)
