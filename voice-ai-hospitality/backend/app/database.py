import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
logger = logging.getLogger(__name__)


def _describe_target(target: dict[str, str | int | None]) -> str:
    return " ".join(f"{key}={value or '-'}" for key, value in target.items())


def database_connection_target() -> dict[str, str | int | None]:
    url = make_url(settings.database_url)
    return {
        "driver": url.drivername,
        "host": url.host,
        "port": url.port,
        "database": url.database,
    }


def check_database_connection(database_engine: Engine | None = None) -> None:
    target_engine = database_engine or engine
    with target_engine.connect() as connection:
        if connection.execute(text("SELECT 1")).scalar_one() != 1:
            raise SQLAlchemyError("Database health query returned an unexpected result.")


def verify_database_connection() -> None:
    target = database_connection_target()
    target_description = _describe_target(target)
    logger.info(
        "database_connection_check_started target=%s",
        target_description,
        extra={"database_target": target},
    )
    try:
        check_database_connection()
    except SQLAlchemyError as exc:
        original_error = getattr(exc, "orig", None)
        logger.error(
            "database_connection_check_failed target=%s error_type=%s database_error_code=%s",
            target_description,
            type(exc).__name__,
            getattr(original_error, "sqlstate", None),
            extra={
                "database_target": target,
                "error_type": type(exc).__name__,
                "database_error_code": getattr(original_error, "sqlstate", None),
            },
        )
        raise SystemExit(
            "Database connection check failed. Review the sanitized diagnostic above; credentials are not logged."
        ) from None
    logger.info(
        "database_connection_check_succeeded target=%s",
        target_description,
        extra={"database_target": target},
    )

class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    verify_database_connection()
