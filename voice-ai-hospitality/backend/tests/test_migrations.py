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
    assert {
        "hotels", "guests", "reservations", "staff_users", "guest_documents",
        "document_verification_history", "hotel_voice_agents",
    } <= tables
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM hotels WHERE id=1")).scalar_one() == "Existing"
    engine.dispose()
    command.check(config)


def test_document_reviewer_migration_preserves_records_and_disables_accounts(tmp_path, monkeypatch):
    database_path = tmp_path / "reviewer-migration.db"
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database_path.as_posix()}")
    config = Config("alembic.ini")
    command.upgrade(config, "20261229_0003")
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO hotels (id, name, timezone) VALUES (1, 'Migration Hotel', 'UTC')"
        ))
        connection.execute(text(
            "INSERT INTO staff_users "
            "(id, username, full_name, email, phone, password_hash, role, hotel_id, active, updated_at, created_at) "
            "VALUES (5, 'legacy-reviewer', 'Legacy Reviewer', 'legacy@example.com', '+10000000001', "
            "'stored-hash', 'document_reviewer', 1, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        for user_id, username, role, hotel_id in (
            (6, "legacy-hotel-admin", "hotel_admin", 1),
            (7, "legacy-receptionist", "receptionist", 1),
            (8, "legacy-super-admin", "super_admin", None),
        ):
            connection.execute(text(
                "INSERT INTO staff_users "
                "(id, username, password_hash, role, hotel_id, active, created_at, full_name, email, phone, updated_at) "
                "VALUES (:id, :username, 'stored-hash', :role, :hotel_id, 1, CURRENT_TIMESTAMP, "
                ":username, :email, '+10000000003', CURRENT_TIMESTAMP)"
            ), {
                "id": user_id,
                "username": username,
                "role": role,
                "hotel_id": hotel_id,
                "email": f"{username}@example.com",
            })
        connection.execute(text(
            "INSERT INTO guests "
            "(id, hotel_id, name, phone, email, preferred_language, created_at, account_user_id) "
            "VALUES (7, 1, 'Guest', '+10000000002', 'guest@example.com', 'en', CURRENT_TIMESTAMP, 6)"
        ))
        connection.execute(text(
            "INSERT INTO rooms (id, hotel_id, room_number, room_type, price_per_night, capacity, active) "
            "VALUES (9, 1, '101', 'Standard', 100, 2, 1)"
        ))
        connection.execute(text(
            "INSERT INTO reservations "
            "(id, reference, hotel_id, guest_id, room_id, check_in, check_out, guests_count, status, total_amount, created_at) "
            "VALUES (10, 'MIGRATION-BOOKING', 1, 7, 9, '2026-12-30', '2026-12-31', 1, 'confirmed', 100, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO guest_documents "
            "(id, hotel_id, guest_id, document_type, original_filename, storage_key, mime_type, file_size, "
            "verification_status, uploaded_by, uploaded_at, updated_at) "
            "VALUES (11, 1, 7, 'passport', 'passport.pdf', 'guest-documents/0123456789abcdef0123456789abcdef.pdf', "
            "'application/pdf', 20, 'verified', 5, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ))
        connection.execute(text(
            "INSERT INTO document_verification_history "
            "(id, document_id, actor_id, previous_status, new_status, notes, created_at) "
            "VALUES (13, 11, 5, 'pending', 'verified', 'Reviewed by legacy account.', CURRENT_TIMESTAMP)"
        ))

    command.upgrade(config, "head")
    columns = {column["name"] for column in inspect(engine).get_columns("staff_users")}
    assert "can_review_documents" in columns
    with engine.connect() as connection:
        reviewer = connection.execute(text(
            "SELECT role, active, can_review_documents FROM staff_users WHERE id = 5"
        )).one()
        assert reviewer == ("staff", 0, 1)
        migrated_roles = connection.execute(text(
            "SELECT id, role FROM staff_users WHERE id IN (6, 7, 8) ORDER BY id"
        )).all()
        assert migrated_roles == [(6, "admin"), (7, "staff"), (8, "admin")]
        assert connection.execute(text(
            "SELECT account_user_id FROM guests WHERE id = 7"
        )).scalar_one() == 6
        assert connection.execute(text(
            "SELECT guest_id, room_id FROM reservations WHERE id = 10"
        )).one() == (7, 9)
        assert connection.execute(text(
            "SELECT uploaded_by FROM guest_documents WHERE id = 11"
        )).scalar_one() == 5
        assert connection.execute(text(
            "SELECT actor_id FROM document_verification_history WHERE id = 13"
        )).scalar_one() == 5
        assert "previous_active=true" in connection.execute(text(
            "SELECT details FROM user_activity WHERE target_user_id = 5"
        )).scalar_one()

    command.downgrade(config, "20261229_0003")
    columns = {column["name"] for column in inspect(engine).get_columns("staff_users")}
    assert "can_review_documents" not in columns
    with engine.connect() as connection:
        reviewer = connection.execute(text(
            "SELECT role, active FROM staff_users WHERE id = 5"
        )).one()
        assert reviewer == ("document_reviewer", 1)
        assert connection.execute(text(
            "SELECT actor_id FROM document_verification_history WHERE id = 13"
        )).scalar_one() == 5
    engine.dispose()
