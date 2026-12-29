from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import Guest, GuestDocument, Hotel, Reservation, Room, StaffUser
from app.security import create_access_token, hash_password

PDF = b"%PDF-1.7\nvalid test fixture"


@pytest.fixture
def document_client(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with TestSession() as db:
        db.add_all([
            Hotel(id=101, name="Hotel One", timezone="UTC"),
            Hotel(id=202, name="Hotel Two", timezone="UTC"),
        ])
        db.flush()
        db.add_all([
            StaffUser(id=1, username="hotel-one", password_hash=hash_password("correct horse battery staple"), role="hotel_admin", hotel_id=101),
            StaffUser(id=2, username="reviewer", password_hash=hash_password("correct horse battery staple"), role="document_reviewer", hotel_id=101),
            StaffUser(id=3, username="hotel-two", password_hash=hash_password("correct horse battery staple"), role="hotel_admin", hotel_id=202),
        ])
        db.flush()
        db.add_all([
            Guest(id=1001, hotel_id=101, name="Guest One", phone="+10000000001"),
            Guest(id=2001, hotel_id=202, name="Guest Two", phone="+20000000001"),
        ])
        db.add(Room(
            id=301, hotel_id=101, room_number="R-101", room_type="standard",
            price_per_night=150.0, capacity=2,
        ))
        db.add(Reservation(
            id=401, reference="TEST-401", hotel_id=101, guest_id=1001, room_id=301,
            check_in=date.today() + timedelta(days=5),
            check_out=date.today() + timedelta(days=7),
            guests_count=1, status="confirmed", total_amount=300.0,
        ))
        db.commit()

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "document_storage_path", str(tmp_path / "private"))
    monkeypatch.setattr(settings, "max_document_size_bytes", 1024)
    monkeypatch.setattr(settings, "document_min_retention_days", 0)
    with TestClient(app) as client:
        with TestSession() as db:
            client.tokens = {
                "hotel-one": create_access_token(db.get(StaffUser, 1)),
                "reviewer": create_access_token(db.get(StaffUser, 2)),
                "hotel-two": create_access_token(db.get(StaffUser, 3)),
            }
        client.storage_path = tmp_path / "private"
        client.test_session = TestSession
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def auth(client, username="hotel-one"):
    return {"Authorization": f"Bearer {client.tokens[username]}"}


def upload_pdf(
    client, headers=None, guest_id=1001, content=PDF, filename="passport.pdf",
    mime="application/pdf", reservation_id=None,
):
    form = {"document_type": "passport", "document_number": "P-123456"}
    if reservation_id is not None:
        form["reservation_id"] = str(reservation_id)
    return client.post(
        f"/api/guests/{guest_id}/documents",
        headers=headers or auth(client),
        data=form,
        files={"file": (filename, content, mime)},
    )


def test_upload_preview_download_and_encrypted_metadata(document_client):
    client = document_client
    response = upload_pdf(client)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["guest_id"] == 1001
    assert result["verification_status"] == "pending"
    assert "document_number" not in result
    assert result["original_filename"] == "passport.pdf"
    assert list(client.storage_path.glob("guest-documents/*"))

    preview = client.get(f"/api/documents/{result['id']}/preview", headers=auth(client))
    download = client.get(f"/api/documents/{result['id']}/download", headers=auth(client))
    assert preview.status_code == 200 and preview.content == PDF
    assert preview.headers["content-disposition"].startswith("inline;")
    assert download.status_code == 200 and download.content == PDF
    assert download.headers["content-disposition"].startswith("attachment;")
    with client.test_session() as db:
        stored = db.get(GuestDocument, result["id"])
        assert stored.document_number_encrypted != "P-123456"
        assert stored.reservation is None


def test_unsupported_file_and_content_mime_mismatch_are_rejected(document_client):
    client = document_client
    assert upload_pdf(client, filename="malware.exe").status_code == 415
    assert upload_pdf(client, filename="image.jpg", mime="image/jpeg").status_code == 415


def test_file_size_limit_is_enforced(document_client):
    response = upload_pdf(document_client, content=b"%PDF-1.7\n" + b"x" * 1024)
    assert response.status_code == 413


def test_authentication_and_hotel_isolation(document_client):
    client = document_client
    assert client.get("/api/guests").status_code == 401
    visible_guests = client.get("/api/guests", headers=auth(client)).json()
    assert [guest["id"] for guest in visible_guests] == [1001]
    uploaded = upload_pdf(client).json()
    denied = client.get(
        f"/api/documents/{uploaded['id']}/download",
        headers=auth(client, "hotel-two"),
    )
    assert denied.status_code == 404
    cross_hotel_guest = upload_pdf(client, headers=auth(client, "hotel-two"), guest_id=1001)
    assert cross_hotel_guest.status_code == 404


def test_document_can_be_associated_only_to_guest_reservation(document_client):
    client = document_client
    associated = upload_pdf(client, reservation_id=401)
    assert associated.status_code == 201
    assert associated.json()["reservation_id"] == 401
    mismatched = upload_pdf(client, guest_id=1001, reservation_id=401, headers=auth(client, "hotel-two"))
    assert mismatched.status_code == 404


def test_metadata_update_and_delete_role_policy(document_client):
    client = document_client
    document_id = upload_pdf(client).json()["id"]
    updated = client.patch(
        f"/api/documents/{document_id}",
        headers=auth(client),
        json={"document_type": "visa", "expiry_date": "2030-12-31"},
    )
    assert updated.status_code == 200
    assert updated.json()["document_type"] == "visa"
    assert updated.json()["expiry_date"] == "2030-12-31"
    assert client.delete(f"/api/documents/{document_id}", headers=auth(client, "reviewer")).status_code == 403


def test_minimum_retention_blocks_early_delete(document_client, monkeypatch):
    client = document_client
    document = upload_pdf(client).json()
    monkeypatch.setattr(settings, "document_min_retention_days", 1)
    response = client.delete(f"/api/documents/{document['id']}", headers=auth(client))
    assert response.status_code == 409
    assert list(client.storage_path.glob("guest-documents/*"))


def test_verification_rejection_and_history(document_client):
    client = document_client
    document_id = upload_pdf(client).json()["id"]
    verified = client.patch(
        f"/api/documents/{document_id}/verify",
        headers=auth(client, "reviewer"),
        json={"notes": "Name matches booking."},
    )
    rejected = client.patch(
        f"/api/documents/{document_id}/reject",
        headers=auth(client, "reviewer"),
        json={"notes": "Image is not legible."},
    )
    assert verified.json()["verification_status"] == "verified"
    assert rejected.json()["verification_status"] == "rejected"
    assert [row["new_status"] for row in rejected.json()["verification_history"]] == ["verified", "rejected"]


def test_delete_removes_private_file_and_hides_document(document_client):
    client = document_client
    created = upload_pdf(client).json()
    response = client.delete(f"/api/documents/{created['id']}", headers=auth(client))
    assert response.status_code == 204
    assert not list(client.storage_path.glob("guest-documents/*"))
    assert client.get(f"/api/documents/{created['id']}", headers=auth(client)).status_code == 404


def test_guest_relationship_and_document_listing_filters(document_client):
    client = document_client
    created = upload_pdf(client).json()
    rows = client.get("/api/guests/1001/documents?category=passport", headers=auth(client)).json()["items"]
    assert [row["id"] for row in rows] == [created["id"]]
    assert client.get("/api/guests/1001/documents?verification_status=rejected", headers=auth(client)).json()["items"] == []
    with client.test_session() as db:
        document = db.scalar(select(GuestDocument).where(GuestDocument.id == created["id"]))
        assert document.guest.name == "Guest One"


def test_login_rejects_invalid_password(document_client):
    response = document_client.post(
        "/api/auth/token",
        data={"username": "hotel-one", "password": "wrong password"},
    )
    assert response.status_code == 401


def test_login_returns_bearer_token(document_client):
    response = document_client.post(
        "/api/auth/token",
        data={"username": "hotel-one", "password": "correct horse battery staple"},
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"

