import httpx
from urllib.parse import quote

from app.config import settings


class FishAudioAgentError(RuntimeError):
    status_code = 502


class FishAudioAgentNotConfigured(FishAudioAgentError):
    status_code = 503


class FishAudioAuthenticationError(FishAudioAgentError):
    status_code = 503


class FishAudioAgentRateLimitError(FishAudioAgentError):
    status_code = 429


class FishAudioAgentTimeout(FishAudioAgentError):
    status_code = 504


class FishAudioAgentService:
    base_url = "https://api.fish.audio/v1/agent"

    def _check_response(self, response: httpx.Response) -> None:
        if response.status_code in {401, 403}:
            raise FishAudioAuthenticationError(
                "Fish Audio rejected FISH_API_KEY or the key lacks agent permission."
            )
        if response.status_code == 429:
            raise FishAudioAgentRateLimitError("Fish Audio agent limit reached; retry later.")
        if not response.is_success:
            raise FishAudioAgentError(
                f"Fish Audio agent request failed with HTTP {response.status_code}."
            )

    async def _post(self, path: str, payload: dict) -> httpx.Response:
        if not settings.fish_api_key:
            raise FishAudioAgentNotConfigured("Set FISH_API_KEY to enable hosted Fish Audio agents.")
        try:
            async with httpx.AsyncClient(timeout=settings.fish_agent_timeout_seconds) as client:
                response = await client.post(
                    f"{self.base_url}/{path}",
                    headers={"Authorization": f"Bearer {settings.fish_api_key}"},
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise FishAudioAgentTimeout("Fish Audio agent request timed out.") from exc
        except httpx.HTTPError as exc:
            raise FishAudioAgentError("Fish Audio agent request failed.") from exc

        self._check_response(response)
        return response

    async def get_phone_number(self, phone_number_id: str) -> dict:
        if not settings.fish_api_key:
            raise FishAudioAgentNotConfigured("Set FISH_API_KEY to configure hosted Fish Audio agents.")
        try:
            async with httpx.AsyncClient(timeout=settings.fish_agent_timeout_seconds) as client:
                response = await client.get(
                    f"{self.base_url}/phone-numbers/{quote(phone_number_id, safe='')}",
                    headers={"Authorization": f"Bearer {settings.fish_api_key}"},
                )
        except httpx.TimeoutException as exc:
            raise FishAudioAgentTimeout("Fish Audio agent request timed out.") from exc
        except httpx.HTTPError as exc:
            raise FishAudioAgentError("Fish Audio agent request failed.") from exc
        self._check_response(response)
        try:
            phone_number = response.json()
        except ValueError as exc:
            raise FishAudioAgentError("Fish Audio returned an invalid phone-number response.") from exc
        if (
            not isinstance(phone_number, dict)
            or phone_number.get("phone_number_id") != phone_number_id
            or not phone_number.get("phone_number")
            or phone_number.get("status") != "active"
        ):
            raise FishAudioAgentError("Fish Audio returned an incomplete phone-number response.")
        return phone_number

    async def get_session(self, session_id: str) -> dict:
        if not settings.fish_api_key:
            raise FishAudioAgentNotConfigured("Set FISH_API_KEY to access hosted Fish Audio sessions.")
        try:
            async with httpx.AsyncClient(timeout=settings.fish_agent_timeout_seconds) as client:
                response = await client.get(
                    f"{self.base_url}/sessions/{quote(session_id, safe='')}",
                    headers={"Authorization": f"Bearer {settings.fish_api_key}"},
                )
        except httpx.TimeoutException as exc:
            raise FishAudioAgentTimeout("Fish Audio agent request timed out.") from exc
        except httpx.HTTPError as exc:
            raise FishAudioAgentError("Fish Audio agent request failed.") from exc
        self._check_response(response)
        try:
            detail = response.json()
        except ValueError as exc:
            raise FishAudioAgentError("Fish Audio returned an invalid session response.") from exc
        if not isinstance(detail, dict) or detail.get("session_id") != session_id:
            raise FishAudioAgentError("Fish Audio returned an incomplete session response.")
        return detail

    async def publish_configuration(
        self,
        agent_id: str,
        execution_mode: str,
        asr_model: str,
        tts_model: str,
        voice_id: str | None,
    ) -> None:
        voice = {"tts_model": tts_model}
        if voice_id:
            voice["voice_id"] = voice_id
        await self._post(
            f"agents/{quote(agent_id, safe='')}/publish",
            {
                "config": {
                    "mode": execution_mode,
                    "asr": {"model": asr_model},
                    "voice": voice,
                }
            },
        )

    async def create_session(self, agent_id: str, end_user_id: str) -> dict:
        response = await self._post(
            "sessions",
            {
                "agent_id": agent_id,
                "end_user_id": end_user_id,
                "tool_events": False,
            },
        )
        try:
            session = response.json()
        except ValueError as exc:
            raise FishAudioAgentError("Fish Audio returned an invalid agent-session response.") from exc
        if (
            not isinstance(session, dict)
            or session.get("transport") != "livekit"
            or not all(session.get(field) for field in ("session_id", "expires_at", "livekit_url", "token"))
        ):
            raise FishAudioAgentError("Fish Audio returned an unsupported or incomplete agent session.")
        return session
