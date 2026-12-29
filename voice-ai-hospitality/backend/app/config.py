from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Voice AI Hospitality"
    environment: str = "development"
    secret_key: str = ""
    database_url: str = "sqlite:///./voiceai.db"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:5173"
    fish_api_key: str = ""
    fish_tts_model: str = "s3-pro"
    fish_asr_model: str = "transcribe-2-pro"
    fish_voice_id: str = ""
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    public_base_url: str = ""
    max_document_size_bytes: int = 10 * 1024 * 1024
    document_storage_backend: str = "local"
    document_storage_path: str = "./private_documents"
    document_s3_bucket: str = ""
    document_s3_region: str = ""
    document_encryption_key: str = ""
    document_min_retention_days: int = 0
    user_min_retention_days: int = 0
    jwt_expiration_minutes: int = 60
    api_rate_limit_per_minute: int = 120
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()

if settings.document_storage_backend not in {"local", "s3"}:
    raise ValueError("DOCUMENT_STORAGE_BACKEND must be either local or s3.")
if settings.max_document_size_bytes <= 0:
    raise ValueError("MAX_DOCUMENT_SIZE_BYTES must be greater than zero.")
if settings.api_rate_limit_per_minute <= 0:
    raise ValueError("API_RATE_LIMIT_PER_MINUTE must be greater than zero.")
if settings.jwt_expiration_minutes <= 0:
    raise ValueError("JWT_EXPIRATION_MINUTES must be greater than zero.")
if settings.document_min_retention_days < 0:
    raise ValueError("DOCUMENT_MIN_RETENTION_DAYS cannot be negative.")
if settings.user_min_retention_days < 0:
    raise ValueError("USER_MIN_RETENTION_DAYS cannot be negative.")
if settings.environment not in {"development", "production"}:
    raise ValueError("ENVIRONMENT must be either development or production.")
if settings.document_storage_backend == "local":
    frontend_directory = Path(__file__).resolve().parents[1].parent / "frontend"
    storage_directory = Path(settings.document_storage_path).resolve()
    if frontend_directory.exists() and (storage_directory == frontend_directory or frontend_directory in storage_directory.parents):
        raise ValueError("Local document storage must be outside the frontend directory.")

if settings.environment == "production":
    if (
        not settings.secret_key
        or len(settings.secret_key) < 32
        or settings.secret_key.lower().startswith("replace_with")
        or settings.secret_key == "development-only-change-this-secret"
    ):
        raise ValueError("SECRET_KEY must contain at least 32 characters in production.")
    if settings.document_storage_backend == "local":
        raise ValueError("Production requires private object storage; set DOCUMENT_STORAGE_BACKEND=s3.")
    if (
        settings.document_storage_backend == "s3"
        and (not settings.document_s3_bucket or settings.document_s3_bucket.lower().startswith("replace"))
    ):
        raise ValueError("DOCUMENT_S3_BUCKET is required when DOCUMENT_STORAGE_BACKEND=s3.")
    if settings.document_s3_region.lower().startswith("replace"):
        raise ValueError("DOCUMENT_S3_REGION must be set to a valid AWS region in production.")
    if settings.document_encryption_key.lower().startswith("replace"):
        raise ValueError("DOCUMENT_ENCRYPTION_KEY must be replaced with a real secret.")
    if "URL_ENCODED_DATABASE_PASSWORD" in settings.database_url.upper():
        raise ValueError("DATABASE_URL must contain the URL-encoded production database password.")
    if not settings.cors_origins.strip():
        raise ValueError("CORS_ORIGINS must contain the trusted dashboard origin in production.")
    origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
    if any(origin == "*" or not origin.startswith("https://") for origin in origins):
        raise ValueError("Production CORS_ORIGINS must contain only explicit HTTPS origins.")
    if settings.public_base_url and not settings.public_base_url.startswith("https://"):
        raise ValueError("PUBLIC_BASE_URL must use HTTPS in production.")
elif not settings.secret_key:
    settings.secret_key = "development-only-secret-change-me"
