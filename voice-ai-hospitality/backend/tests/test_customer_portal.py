from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import customer_routes
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import Call, Guest, Hotel, Room, StaffUser, Transcript, UserActivity
from app.security import create_access_token, hash_password

PDF = b"%PDF-1.7\nportal test file"
PASSWORD = "correct horse battery staple"


@pytest.fixture
def portal_client(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with TestSession() as db:
        db.add_all([
            Hotel(
                id=10,
                name="Harbor Hotel",
                timezone="Asia/Kolkata",
                location="Mumbai",
                address="1 Waterfront Road",
                description="Guest property profile from database.",
                contact_phone="+910000000000",
                amenities=["Wi-Fi", "Pool"],
                room_categories=["Deluxe"],
                check_in_time="14:00",
                services=["Laundry"],
            ),
            Hotel(id=20, name="Hill Hotel", timezone="Asia/Kolkata"),
        ])
        db.flush()
        db.add_all([
            StaffUser(id=1, username="super", full_name="Super Admin", email="super@example.com", password_hash=hash_password(PASSWORD), role="super_admin", hotel_id=None),
            StaffUser(id=2, username="manager", full_name="Hotel Manager", email="manager@example.com", password_hash=hash_password(PASSWORD), role="hotel_admin", hotel_id=10),
            StaffUser(id=3, username="frontdesk", full_name="Front Desk", email="frontdesk@example.com", password_hash=hash_password(PASSWORD), role="receptionist", hotel_id=10),
            StaffUser(id=4, username="guest@example.com", full_name="Guest One", email="guest@example.com", phone="+911234567890", password_hash=hash_password(PASSWORD), role="guest", hotel_id=10),
            StaffUser(id=5, username="guest2@example.com", full_name="Guest Two", email="guest2@example.com", phone="+919876543210", password_hash=hash_password(PASSWORD), role="guest", hotel_id=20),
        ])
        db.flush()
        db.add_all([
            Guest(id=101, hotel_id=10, name="Guest One", phone="+911234567890", email="guest@example.com", account_user_id=4),
            Guest(id=201, hotel_id=20, name="Guest Two", phone="+919876543210", email="guest2@example.com", account_user_id=5),
            Room(id=301, hotel_id=10, room_number="A-101", room_type="Deluxe", price_per_night=200, capacity=2),
        ])
        db.commit()

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "document_storage_path", str(tmp_path / "private"))
    monkeypatch.setattr(settings, "max_document_size_bytes", 1024)
    monkeypatch.setattr(settings, "fish_api_key", "")
    monkeypatch.setattr(settings, "llm_api_key", "")
    with TestClient(app) as client:
        with TestSession() as db:
            client.tokens = {
                "super": create_access_token(db.get(StaffUser, 1)),
                "manager": create_access_token(db.get(StaffUser, 2)),
                "frontdesk": create_access_token(db.get(StaffUser, 3)),
                "guest": create_access_token(db.get(StaffUser, 4)),
                "guest2": create_access_token(db.get(StaffUser, 5)),
            }
        client.test_session = TestSession
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def auth(client, account="guest"):
    return {"Authorization": f"Bearer {client.tokens[account]}"}


def test_public_guest_registration_lists_properties_and_only_creates_guest_accounts(portal_client):
    client = portal_client
    properties = client.get("/api/auth/properties")
    assert properties.status_code == 200
    assert properties.json() == [
        {"id": 10, "name": "Harbor Hotel"},
        {"id": 20, "name": "Hill Hotel"},
    ]

    response = client.post("/api/auth/register", json={
        "full_name": "New Customer",
        "email": "newcustomer@example.com",
        "phone": "+911112223333",
        "password": PASSWORD,
        "hotel_id": 20,
        "role": "super_admin",
    })
    assert response.status_code == 201, response.text
    assert response.json()["email"] == "newcustomer@example.com"

    login = client.post("/api/auth/token", data={
        "username": "newcustomer@example.com",
        "password": PASSWORD,
    })
    assert login.status_code == 200
    profile = client.get("/api/auth/me", headers={
        "Authorization": f"Bearer {login.json()['access_token']}",
    })
    assert profile.status_code == 200
    assert profile.json()["role"] == "guest"
    assert profile.json()["hotel_id"] == 20
    assert client.get("/api/dashboard/summary", headers={
        "Authorization": f"Bearer {login.json()['access_token']}",
    }).status_code == 403

    with client.test_session() as db:
        activity = db.scalar(select(UserActivity).where(UserActivity.target_user_id == profile.json()["id"]))
        guest = db.scalar(select(Guest).where(Guest.account_user_id == profile.json()["id"]))
        assert activity and activity.actor_id is None
        assert guest and guest.hotel_id == 20


def test_public_guest_registration_does_not_claim_existing_guest_profiles(portal_client):
    client = portal_client
    with client.test_session() as db:
        db.add(Guest(
            hotel_id=20,
            name="Existing Booking Guest",
            phone="+911234567890",
            email="existing.guest@example.com",
        ))
        db.commit()

    response = client.post("/api/auth/register", json={
        "full_name": "Impersonator",
        "email": "existing.guest@example.com",
        "phone": "+911112223333",
        "password": PASSWORD,
        "hotel_id": 20,
    })
    assert response.status_code == 409
    with client.test_session() as db:
        assert db.scalar(select(StaffUser.id).where(StaffUser.email == "existing.guest@example.com")) is None


def test_user_management_creates_accounts_and_blocks_admin_role_escalation(portal_client):
    client = portal_client
    body = {
        "full_name": "New Guest",
        "email": "newguest@example.com",
        "phone": "+911111111111",
        "password": PASSWORD,
        "role": "guest",
        "hotel_id": 10,
        "is_active": True,
    }
    created = client.post("/api/users", headers=auth(client, "manager"), json=body)
    assert created.status_code == 201, created.text
    account = created.json()
    assert account["role"] == "guest"
    assert account["hotel_id"] == 10
    assert account["email"] == "newguest@example.com"
    with client.test_session() as db:
        profile = db.scalar(select(Guest).where(Guest.account_user_id == account["id"]))
        assert profile is not None and profile.hotel_id == 10
    login = client.post("/api/auth/token", data={"username": "newguest@example.com", "password": PASSWORD})
    assert login.status_code == 200

    escalated = client.post("/api/users", headers=auth(client, "manager"), json={**body, "email": "admin2@example.com", "role": "hotel_admin"})
    assert escalated.status_code == 403
    super_escalation = client.post("/api/users", headers=auth(client, "super"), json={**body, "email": "root2@example.com", "role": "super_admin"})
    assert super_escalation.status_code == 422
    cross_property = client.post("/api/users", headers=auth(client, "manager"), json={**body, "email": "other@example.com", "hotel_id": 20})
    assert cross_property.status_code == 404
    privilege_update = client.patch(
        f"/api/users/{account['id']}",
        headers=auth(client, "manager"),
        json={"role": "hotel_admin"},
    )
    assert privilege_update.status_code == 403


def test_customer_is_redirect_target_uses_assigned_property_and_cannot_access_staff_apis(portal_client):
    client = portal_client
    response = client.get("/api/customer/property", headers=auth(client))
    assert response.status_code == 200
    property_data = response.json()
    assert property_data["name"] == "Harbor Hotel"
    assert property_data["location"] == "Mumbai"
    assert property_data["amenities"] == ["Wi-Fi", "Pool"]
    assert property_data["room_categories"] == ["Deluxe"]
    updated_property = client.patch("/api/hotel", headers=auth(client, "manager"), json={
        "description": "Updated property description.",
        "services": ["Laundry", "Airport pickup"],
    })
    assert updated_property.status_code == 200
    assert updated_property.json()["services"] == ["Laundry", "Airport pickup"]
    assert client.patch("/api/hotel?hotel_id=20", headers=auth(client, "manager"), json={"name": "Other"}).status_code == 404
    assert client.get("/api/customer/property", headers=auth(client)).json()["description"] == "Updated property description."
    assert client.get("/api/dashboard/summary", headers=auth(client)).status_code == 403
    assert client.get("/api/guests", headers=auth(client)).status_code == 403
    assert client.get("/api/documents/123", headers=auth(client)).status_code == 403
    assert client.get("/api/users", headers=auth(client, "frontdesk")).status_code == 403
    assert client.get("/api/admin/system-summary", headers=auth(client, "manager")).status_code == 403
    system = client.get("/api/admin/system-summary", headers=auth(client, "super"))
    assert system.status_code == 200 and system.json()["properties"] == 2
    profile = client.patch("/api/customer/profile", headers=auth(client), json={"full_name": "Updated Guest"})
    assert profile.status_code == 200 and profile.json()["full_name"] == "Updated Guest"


def test_guest_request_status_history_attachment_and_owner_isolation(portal_client):
    client = portal_client
    response = client.post(
        "/api/customer/requests",
        headers=auth(client),
        data={
            "category": "housekeeping",
            "title": "Extra towels",
            "description": "Please bring two towels.",
            "room_number": "A-101",
            "priority": "normal",
            "preferred_service_time": (date.today() + timedelta(days=1)).isoformat() + "T15:00:00",
        },
        files={"file": ("request.pdf", PDF, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["request_number"].startswith("SR-")
    assert created["status"] == "submitted"
    assert created["attachment_name"] == "request.pdf"
    assert len(created["history"]) == 1

    staff_inbox = client.get("/api/service-requests", headers=auth(client, "frontdesk"))
    assert [row["id"] for row in staff_inbox.json()["items"]] == [created["id"]]
    updated = client.patch(
        f"/api/service-requests/{created['id']}",
        headers=auth(client, "frontdesk"),
        json={"status": "in_progress", "assigned_staff_id": 3, "notes": "Staff has accepted."},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "in_progress"
    assert updated.json()["assigned_staff_name"] == "Front Desk"

    own = client.get("/api/customer/requests", headers=auth(client)).json()["items"]
    assert own[0]["status"] == "in_progress"
    history = own[0]["history"]
    assert [row["new_status"] for row in history] == ["submitted", "in_progress"]
    assert client.get(f"/api/customer/requests/{created['id']}/attachment", headers=auth(client)).content == PDF
    assert client.get(f"/api/customer/requests/{created['id']}", headers=auth(client, "guest2")).status_code == 404
    assert client.get("/api/service-requests", headers=auth(client, "guest2")).status_code == 403
    unassigned = client.patch(
        f"/api/service-requests/{created['id']}",
        headers=auth(client, "frontdesk"),
        json={"status": "in_progress", "assigned_staff_id": None},
    )
    assert unassigned.status_code == 200 and unassigned.json()["assigned_staff_id"] is None

    with client.test_session() as db:
        assert db.scalar(select(Guest.account_user_id).where(Guest.id == 101)) == 4


def test_invalid_request_room_and_callback_request_are_validated(portal_client):
    client = portal_client
    invalid_room = client.post("/api/customer/requests", headers=auth(client), data={
        "category": "maintenance", "title": "Fix light", "description": "Room light is out.", "room_number": "B-999",
    })
    assert invalid_room.status_code == 422

    callback = client.post("/api/customer/callback-requests", headers=auth(client), json={
        "phone_number": "+19999999999",
        "preferred_time": "Today after 5 PM",
        "reason": "Please call about restaurant hours.",
    })
    assert callback.status_code == 201
    assert callback.json()["phone_number"] == "+911234567890"
    inbox = client.get("/api/callback-requests", headers=auth(client, "manager"))
    assert inbox.status_code == 200
    assert inbox.json()["items"][0]["user_name"] == "Guest One"
    assert client.get("/api/customer/callback-requests", headers=auth(client, "guest2")).json()["items"] == []


def test_user_filters_status_activity_and_soft_delete(portal_client, monkeypatch):
    client = portal_client
    created = client.post("/api/users", headers=auth(client, "manager"), json={
        "full_name": "Inactive Guest",
        "email": "inactive@example.com",
        "phone": "+911111111112",
        "password": PASSWORD,
        "role": "guest",
        "hotel_id": 10,
        "is_active": True,
    }).json()
    assert client.get("/api/users?search=inactive", headers=auth(client, "manager")).json()["items"][0]["id"] == created["id"]
    assert client.get(f"/api/users/{created['id']}/activity", headers=auth(client, "manager")).json()[0]["action"] == "created"
    monkeypatch.setattr(settings, "user_min_retention_days", 30)
    blocked = client.delete(f"/api/users/{created['id']}", headers=auth(client, "manager"))
    assert blocked.status_code == 409
    monkeypatch.setattr(settings, "user_min_retention_days", 0)
    deleted = client.delete(f"/api/users/{created['id']}", headers=auth(client, "manager"))
    assert deleted.status_code == 204
    with client.test_session() as db:
        archived = db.get(StaffUser, created["id"])
        assert archived and not archived.active and archived.deleted_at is not None
    assert client.post("/api/auth/token", data={"username": "inactive@example.com", "password": PASSWORD}).status_code == 401


def test_calls_and_transcripts_are_limited_to_the_authenticated_customer(portal_client):
    client = portal_client
    with client.test_session() as db:
        call = Call(hotel_id=10, user_id=4, phone="+911234567890", language="en", intent="hotel_enquiry", status="completed", handled_by="ai", summary="Own call.")
        db.add(call)
        db.flush()
        db.add(Transcript(call_id=call.id, speaker="guest", message="My private question."))
        db.commit()
        call_id = call.id
    records = client.get("/api/customer/calls", headers=auth(client)).json()["items"]
    assert [item["id"] for item in records] == [call_id]
    transcript = client.get(f"/api/customer/calls/{call_id}/transcript", headers=auth(client))
    assert transcript.status_code == 200
    assert transcript.json()["items"][0]["message"] == "My private question."
    assert client.get(f"/api/customer/calls/{call_id}/transcript", headers=auth(client, "guest2")).status_code == 404


def test_voice_routes_report_unavailable_instead_of_faking_a_call(portal_client):
    client = portal_client
    availability = client.get("/api/customer/voice/availability", headers=auth(client))
    assert availability.status_code == 200
    assert availability.json() == {
        "fish_audio_configured": False,
        "llm_configured": False,
        "voice_turns_available": False,
        "live_streaming_available": False,
    }
    assert client.post("/api/customer/voice/chat", headers=auth(client), json={
        "message": "Hello",
        "session_id": "session-test",
    }).status_code == 503


def test_configured_voice_turn_uses_authenticated_customer_and_returns_audio(portal_client, monkeypatch):
    client = portal_client
    monkeypatch.setattr(settings, "fish_api_key", "test-provider-key")
    monkeypatch.setattr(settings, "llm_api_key", "test-llm-key")

    async def fake_transcribe(self, filename, content):
        assert filename == "voice.webm" and content
        return "Please send towels."

    async def fake_synthesize(self, text):
        assert text == "Towels are on the way."
        return b"test-mp3"

    async def fake_handle_message(db, hotel_id, message, session_id, language, guest_name, phone, user_id=None, guest_id=None):
        call = Call(
            hotel_id=hotel_id,
            user_id=user_id,
            guest_id=guest_id,
            phone=phone,
            language=language,
            intent="housekeeping",
            status="completed",
            handled_by="ai",
            summary=f"Session {session_id}: {message}",
        )
        db.add(call)
        db.flush()
        db.add_all([
            Transcript(call_id=call.id, speaker="guest", message=message),
            Transcript(call_id=call.id, speaker="assistant", message="Towels are on the way."),
        ])
        db.commit()
        return {"reply": "Towels are on the way.", "call_id": call.id, "escalated": False}

    monkeypatch.setattr(customer_routes.FishAudioService, "transcribe", fake_transcribe)
    monkeypatch.setattr(customer_routes.FishAudioService, "synthesize", fake_synthesize)
    monkeypatch.setattr(customer_routes, "handle_message", fake_handle_message)
    assert client.get("/api/customer/voice/availability", headers=auth(client)).json()["voice_turns_available"]
    transcribed = client.post(
        "/api/customer/voice/transcribe",
        headers=auth(client),
        files={"audio": ("voice.webm", b"webm-audio", "audio/webm")},
    )
    assert transcribed.status_code == 200 and transcribed.json()["text"] == "Please send towels."
    chat = client.post("/api/customer/voice/chat", headers=auth(client), json={
        "message": transcribed.json()["text"],
        "session_id": "voice-session",
    })
    assert chat.status_code == 200 and chat.json()["reply"] == "Towels are on the way."
    audio = client.post("/api/customer/voice/synthesize", headers=auth(client), json={"text": chat.json()["reply"]})
    assert audio.status_code == 200 and audio.content == b"test-mp3"
    calls = client.get("/api/customer/calls", headers=auth(client)).json()["items"]
    assert len(calls) == 1 and calls[0]["transcript_available"]
