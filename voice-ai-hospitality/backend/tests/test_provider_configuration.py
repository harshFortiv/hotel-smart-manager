import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import settings
from app.main import app
from app.services.fish_audio import FishAudioNotConfigured, FishAudioService


def test_missing_fish_audio_key_is_explicit(monkeypatch):
    monkeypatch.setattr(settings, "fish_api_key", "")
    with pytest.raises(FishAudioNotConfigured, match="FISH_API_KEY"):
        FishAudioService()._headers(settings.fish_tts_model)


def test_twilio_webhook_requires_credentials(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    with TestClient(app) as client:
        response = client.post("/api/telephony/incoming", data={"From": "+10000000000"})
    assert response.status_code == 503
    assert "TWILIO_AUTH_TOKEN" in response.json()["detail"]


def test_twilio_webhook_rejects_invalid_signature(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", "test-token")
    monkeypatch.setattr(settings, "public_base_url", "https://hotel.example.test")
    with TestClient(app) as client:
        response = client.post(
            "/api/telephony/incoming",
            data={"From": "+10000000000"},
            headers={"X-Twilio-Signature": "invalid"},
        )
    assert response.status_code == 403


def test_twilio_webhook_accepts_valid_signature(monkeypatch):
    token = "test-token"
    monkeypatch.setattr(settings, "twilio_auth_token", token)
    monkeypatch.setattr(settings, "public_base_url", "https://hotel.example.test")
    values = {"From": "+10000000000"}
    signature = RequestValidator(token).compute_signature(
        "https://hotel.example.test/api/telephony/incoming", values
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/telephony/incoming",
            data=values,
            headers={"X-Twilio-Signature": signature},
        )
    assert response.status_code == 200
    assert "Welcome." in response.text
