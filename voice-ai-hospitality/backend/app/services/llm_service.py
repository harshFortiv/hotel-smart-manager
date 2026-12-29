import httpx
from app.config import settings


class LLMNotConfigured(RuntimeError):
    pass


class LLMService:
    async def respond(self, message: str, context: str = "", language: str = "auto") -> str:
        if not settings.llm_api_key:
            raise LLMNotConfigured("LLM_API_KEY is not configured; chat is unavailable.")
        system = ("You are a careful multilingual hotel receptionist. Answer only from supplied hotel context for hotel-specific facts. "
                  "Never invent room availability, rates, policies, or booking confirmations. Use tools/backend for transactions. "
                  "If the request is sensitive, urgent, uncertain, or asks for a human, say you will connect hotel staff. "
                  f"Reply in the guest's language ({language}) when possible. Context: {context or 'No relevant hotel knowledge found.'}")
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(settings.llm_base_url.rstrip("/") + "/chat/completions", headers={"Authorization": f"Bearer {settings.llm_api_key}"}, json={"model": settings.llm_model, "messages": [{"role":"system","content":system},{"role":"user","content":message}], "temperature":0.2})
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
