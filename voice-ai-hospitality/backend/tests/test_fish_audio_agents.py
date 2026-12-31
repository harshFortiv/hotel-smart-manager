import asyncio

import httpx
import pytest

import app.services.fish_audio_agents as fish_agents
from app.config import settings
from app.services.fish_audio_agents import (
    FishAudioAgentError,
    FishAudioAgentNotConfigured,
    FishAudioAgentRateLimitError,
    FishAudioAgentService,
    FishAudioAgentTimeout,
    FishAudioAuthenticationError,
)


SESSION = {
    "session_id": "fish-session-id",
    "expires_at": "2026-12-30T10:00:00Z",
    "max_duration_seconds": 1800,
    "transport": "livekit",
    "livekit_url": "wss://livekit.example.test",
    "token": "short-lived-session-token",
}


def mock_fish_api(monkeypatch, handler):
    original_client = httpx.AsyncClient

    def client_factory(*args, **kwargs):
        return original_client(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(fish_agents.httpx, "AsyncClient", client_factory)


def test_hosted_session_uses_server_auth_and_official_agent_sessions_api(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(201, json=SESSION)

    mock_fish_api(monkeypatch, handler)
    result = asyncio.run(FishAudioAgentService().create_session("hotel-agent-101", "101:42"))

    request = requests[0]
    assert request.url == "https://api.fish.audio/v1/agent/sessions"
    assert request.headers["Authorization"] == "Bearer server-only-key"
    assert request.read() == b'{"agent_id":"hotel-agent-101","end_user_id":"101:42","tool_events":false}'
    assert result == SESSION


def test_hosted_agent_configuration_publishes_mode_asr_and_tts(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    captured = {}

    def handler(request):
        captured["request"] = request
        return httpx.Response(200, json={"version_number": 2})

    mock_fish_api(monkeypatch, handler)
    asyncio.run(
        FishAudioAgentService().publish_configuration(
            "hotel-agent", "pipeline", "transcribe-2-pro", "s3-pro", "hotel-voice"
        )
    )

    request = captured["request"]
    assert request.url == "https://api.fish.audio/v1/agent/agents/hotel-agent/publish"
    assert request.headers["Authorization"] == "Bearer server-only-key"
    assert request.read() == (
        b'{"config":{"mode":"pipeline","asr":{"model":"transcribe-2-pro"},'
        b'"voice":{"tts_model":"s3-pro","voice_id":"hotel-voice"}}}'
    )


def test_fish_phone_number_lookup_is_authenticated_and_returns_agent_binding(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    captured = {}
    expected = {
        "phone_number_id": "line-id",
        "phone_number": "+14155550102",
        "agent_id": "hotel-agent",
        "status": "active",
    }

    def handler(request):
        captured["request"] = request
        return httpx.Response(200, json=expected)

    mock_fish_api(monkeypatch, handler)
    result = asyncio.run(FishAudioAgentService().get_phone_number("line-id"))

    assert captured["request"].url == "https://api.fish.audio/v1/agent/phone-numbers/line-id"
    assert captured["request"].headers["Authorization"] == "Bearer server-only-key"
    assert result == expected


def test_hosted_session_detail_is_authenticated_and_validated(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    expected = {
        "session_id": "fish-session-id",
        "agent_id": "hotel-agent",
        "status": "completed",
        "items": [{"type": "message", "role": "user", "content": "Hello"}],
    }
    captured = {}

    def handler(request):
        captured["request"] = request
        return httpx.Response(200, json=expected)

    mock_fish_api(monkeypatch, handler)
    result = asyncio.run(FishAudioAgentService().get_session("fish-session-id"))

    assert captured["request"].url == "https://api.fish.audio/v1/agent/sessions/fish-session-id"
    assert captured["request"].headers["Authorization"] == "Bearer server-only-key"
    assert result == expected


def test_missing_fish_api_key_is_explicit(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "")
    with pytest.raises(FishAudioAgentNotConfigured, match="FISH_API_KEY"):
        asyncio.run(FishAudioAgentService().create_session("hotel-agent", "1:2"))


def test_fish_authentication_failure_is_explicit_without_leaking_response(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "invalid-key")
    mock_fish_api(
        monkeypatch,
        lambda request: httpx.Response(401, json={"message": "sensitive provider response"}),
    )

    with pytest.raises(FishAudioAuthenticationError, match="FISH_API_KEY") as error:
        asyncio.run(FishAudioAgentService().create_session("hotel-agent", "1:2"))

    assert "sensitive provider response" not in str(error.value)


def test_fish_api_failures_are_not_returned_as_successful_sessions(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    mock_fish_api(monkeypatch, lambda request: httpx.Response(422, json={"message": "invalid agent"}))

    with pytest.raises(FishAudioAgentError, match="HTTP 422"):
        asyncio.run(FishAudioAgentService().create_session("unpublished-agent", "1:2"))


def test_fish_rate_limit_is_reported_for_retry(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    mock_fish_api(monkeypatch, lambda request: httpx.Response(429, json={"message": "retry later"}))

    with pytest.raises(FishAudioAgentRateLimitError, match="retry later"):
        asyncio.run(FishAudioAgentService().create_session("hotel-agent", "1:2"))


def test_fish_api_timeout_is_reported(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")

    def timeout(request):
        raise httpx.ReadTimeout("provider timeout", request=request)

    mock_fish_api(monkeypatch, timeout)
    with pytest.raises(FishAudioAgentTimeout, match="timed out"):
        asyncio.run(FishAudioAgentService().create_session("hotel-agent", "1:2"))


def test_unrecognized_session_transport_fails_explicitly(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "server-only-key")
    unsupported = {**SESSION, "transport": "unknown"}
    mock_fish_api(monkeypatch, lambda request: httpx.Response(201, json=unsupported))

    with pytest.raises(FishAudioAgentError, match="unsupported or incomplete"):
        asyncio.run(FishAudioAgentService().create_session("hotel-agent", "1:2"))
