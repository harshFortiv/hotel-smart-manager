import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from pydantic import ValidationError
from twilio.request_validator import RequestValidator

from app.config import Settings, settings
from app.database import check_database_connection
from app.main import app
from app.services.fish_audio import FishAudioNotConfigured, FishAudioService


@pytest.mark.parametrize("host", ["localhost", "db"])
def test_postgres_credentials_build_a_url_with_special_characters_encoded(host):
    password = "p@ss:/?#%word"
    configured = Settings(
        _env_file=None,
        database_url="",
        db_host=host,
        db_port=5432,
        postgres_user="voiceai",
        postgres_password=password,
        postgres_db="voiceai",
    )

    url = make_url(configured.database_url)
    assert url.host == host
    assert url.username == "voiceai"
    assert url.password == password
    assert url.database == "voiceai"
    assert "%40" in configured.database_url
    assert "%2F" in configured.database_url


def test_postgres_configuration_requires_all_connection_credentials():
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD"):
        Settings(
            _env_file=None,
            database_url="",
            db_host="localhost",
            postgres_user="voiceai",
            postgres_password="",
            postgres_db="voiceai",
        )


def test_postgres_credentials_require_a_host_instead_of_falling_back_to_sqlite():
    with pytest.raises(ValidationError, match="DB_HOST is required"):
        Settings(
            _env_file=None,
            database_url="",
            db_host="",
            postgres_user="voiceai",
            postgres_password="password",
            postgres_db="voiceai",
        )


def test_explicit_postgres_url_requires_encoded_credentials_and_database():
    with pytest.raises(ValidationError, match="must include a host"):
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://voiceai:encoded%40password@localhost",
        )


def test_explicit_postgres_url_rejects_mismatched_password_configuration():
    with pytest.raises(ValidationError, match="DATABASE_URL and POSTGRES_USER") as error:
        Settings(
            _env_file=None,
            database_url="postgresql+psycopg://voiceai:url-password@localhost:5432/voiceai",
            postgres_user="voiceai",
            postgres_db="voiceai",
            postgres_password="container-password",
        )
    assert "url-password" not in str(error.value)
    assert "container-password" not in str(error.value)


def test_backend_env_file_values_override_project_env_file_values(tmp_path):
    project_env = tmp_path / ".env"
    backend_env = tmp_path / "backend.env"
    project_env.write_text(
        "DB_HOST=localhost\nPOSTGRES_DB=voiceai\nPOSTGRES_USER=voiceai\nPOSTGRES_PASSWORD=project-password\n",
        encoding="utf-8",
    )
    backend_env.write_text(
        "DB_HOST=db\nPOSTGRES_DB=voiceai\nPOSTGRES_USER=voiceai\nPOSTGRES_PASSWORD=backend-password\n",
        encoding="utf-8",
    )

    configured = Settings(
        _env_file=(project_env, backend_env),
        database_url="",
    )

    url = make_url(configured.database_url)
    assert url.host == "db"
    assert url.password == "backend-password"


def test_database_health_check_executes_a_connection_probe():
    test_engine = create_engine("sqlite://")
    try:
        check_database_connection(test_engine)
    finally:
        test_engine.dispose()


def test_database_target_does_not_include_credentials(monkeypatch):
    from app import database

    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+psycopg://voiceai:must-not-leak@db:5432/voiceai",
    )

    target = database.database_connection_target()

    assert target == {
        "driver": "postgresql+psycopg",
        "host": "db",
        "port": 5432,
        "database": "voiceai",
    }
    assert "password" not in target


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
    assert "not configured" in response.text
