from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.config import settings


def test_initial_migration_creates_schema(tmp_path, monkeypatch):
    database_path = tmp_path / "migration.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database_path.as_posix()}")
    config = Config("alembic.ini")
    command.upgrade(config, "20261229_0001")
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO hotels (id, name, timezone) VALUES (1, 'Existing', 'UTC')"))
    command.upgrade(config, "head")
    tables = set(inspect(engine).get_table_names())
    assert {"hotels", "guests", "reservations", "staff_users", "guest_documents", "document_verification_history"} <= tables
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM hotels WHERE id=1")).scalar_one() == "Existing"
    engine.dispose()
    command.check(config)
