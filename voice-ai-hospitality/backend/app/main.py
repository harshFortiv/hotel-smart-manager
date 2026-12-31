from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
import logging
import json
import time
from datetime import datetime, timezone

from app.config import settings
from app.database import check_database_connection, database_connection_target
from app.api.auth_routes import router as auth_router
from app.api.document_routes import router as document_router
from app.api.user_routes import router as user_router
from app.api.customer_routes import router as customer_router
from app.api.staff_request_routes import router as staff_request_router
from app.api.routes import router
from app.telephony.twilio_webhook import router as telephony_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.getLogger(__name__).info(
        "database_connection_configured",
        extra={"database_target": database_connection_target()},
    )
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        yield
    finally:
        await app.state.redis.aclose()

app = FastAPI(title=settings.app_name, version="1.0.0", description="Modular multilingual hotel voice AI starter", lifespan=lifespan)
app.state.rate_buckets = {}
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Twilio-Signature"],
)
app.include_router(auth_router)
app.include_router(user_router)
app.include_router(customer_router)
app.include_router(staff_request_router)
app.include_router(router)
app.include_router(document_router)
app.include_router(telephony_router)

@app.get("/health")
def health():
    return {"status": "healthy", "service": "voice-ai-hospitality"}


@app.get("/ready")
async def readiness(request: Request):
    try:
        check_database_connection()
        if settings.environment == "production":
            await request.app.state.redis.ping()
    except (RedisError, SQLAlchemyError) as exc:
        logging.getLogger(__name__).error("readiness_check_failed", extra={"error_type": type(exc).__name__})
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ready"}


@app.middleware("http")
async def api_rate_limit(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        forwarded_address = request.headers.get("X-Real-IP") if settings.environment == "production" else None
        address = forwarded_address or (request.client.host if request.client else "unknown")
        bucket = int(time.time() // 60)
        key = f"rate:{address}:{bucket}"
        if settings.environment == "production":
            try:
                count = await request.app.state.redis.incr(key)
                await request.app.state.redis.expire(key, 70)
            except RedisError:
                logging.getLogger(__name__).error("rate_limit_backend_unavailable")
                return JSONResponse(status_code=503, content={"detail": "Rate limiting is unavailable."})
        else:
            buckets = request.app.state.rate_buckets
            count = buckets.get(key, 0) + 1
            buckets[key] = count
            if len(buckets) > 10_000:
                request.app.state.rate_buckets = {key: count}
        if count > settings.api_rate_limit_per_minute:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded."})
    started = time.perf_counter()
    response = await call_next(request)
    logging.getLogger("voice_ai.http").info(
        "http_request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        },
    )
    return response


class JsonLogFormatter(logging.Formatter):
    def format(self, record):
        item = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key in ("method", "path", "status_code", "duration_ms", "error_type"):
            if hasattr(record, key):
                item[key] = getattr(record, key)
        return json.dumps(item)


logging.basicConfig(level=logging.INFO)
for log_handler in logging.getLogger().handlers:
    log_handler.setFormatter(JsonLogFormatter())
