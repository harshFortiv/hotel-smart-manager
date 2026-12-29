import httpx
from app.config import settings

class FishAudioNotConfigured(RuntimeError): pass

class FishAudioService:
    base_url = "https://api.fish.audio/v1"
    def _headers(self, model: str):
        if not settings.fish_api_key: raise FishAudioNotConfigured("Set FISH_API_KEY in .env to enable Fish Audio.")
        return {"Authorization": f"Bearer {settings.fish_api_key}", "model": model}

    async def synthesize(self, text: str) -> bytes:
        headers = self._headers(settings.fish_tts_model)
        headers["Content-Type"] = "application/json"
        payload = {"text": text, "format": "mp3"}
        if settings.fish_voice_id: payload["reference_id"] = settings.fish_voice_id
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(f"{self.base_url}/tts", headers=headers, json=payload)
            response.raise_for_status()
            return response.content

    async def transcribe(self, filename: str, content: bytes) -> str:
        headers = self._headers(settings.fish_asr_model)
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(f"{self.base_url}/asr", headers=headers, files={"audio": (filename, content)})
            response.raise_for_status()
            data = response.json()
            return data.get("text", "")
