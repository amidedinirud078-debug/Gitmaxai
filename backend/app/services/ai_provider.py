import httpx
from ..config import settings
class OpenAICompatibleProvider:
    @property
    def available(self) -> bool:
        return bool(settings.ai_base_url and settings.ai_api_key and settings.ai_model)
    async def complete(self, prompt: str) -> str:
        url = settings.ai_base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {settings.ai_api_key}"}
        body = {"model": settings.ai_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2}
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
def get_ai_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider()
