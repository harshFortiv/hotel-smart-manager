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
from app.models import Call, Guest, Hotel, HotelVoiceAgent, Room, StaffUser, Transcript, UserActivity
from app.security import create_access_token, hash_password
from app.services.fish_audio_agents import FishAudioAgentService
from twilio.request_validator import RequestValidator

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
        ])
        db.flush()
        db.add_all([
            StaffUser(id=1, username="admin", full_name="Admin", email="admin@example.com", password_hash=hash_password(PASSWORD), role="admin", hotel_id=10),
            StaffUser(id=2, username="manager", full_name="Hotel Admin", email="manager@example.com", password_hash=hash_password(PASSWORD), role="admin", hotel_id=10),
            StaffUser(id=3, username="frontdesk", full_name="Front Desk", email="frontdesk@example.com", password_hash=hash_password(PASSWORD), role="staff", hotel_id=10),
            StaffUser(id=4, username="guest@example.com", full_name="Guest One", email="guest@example.com", phone="+911234567890", password_hash=hash_password(PASSWORD), role="guest", hotel_id=10),
            StaffUser(id=5, username="guest2@example.com", full_name="Guest Two", email="guest2@example.com", phone="+919876543210", password_hash=hash_password(PASSWORD), role="guest", hotel_id=10),
        ])
        db.flush()
        db.add_all([
            Guest(id=101, hotel_id=10, name="Guest One", phone="+911234567890", email="guest@example.com", account_user_id=4),
            Guest(id=201, hotel_id=10, name="Guest Two", phone="+919876543210", email="guest2@example.com", account_user_id=5),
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
    monkeypatch.setattr(settings, "fish_agent_id", "")
    with TestClient(app) as client:
        with TestSession() as db:
            client.tokens = {
                "admin": create_access_token(db.get(StaffUser, 1)),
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


def test_public_guest_registration_needs_no_hotel_id_and_only_creates_guest_accounts(portal_client):
    client = portal_client
    assert client.get("/api/auth/properties").status_code == 404

    selected_hotel = client.post("/api/auth/register", json={
        "full_name": "Hotel Selector",
        "email": "hotel.selector@example.com",
        "phone": "+911112223332",
        "password": PASSWORD,
        "hotel_id": 10,
    })
    assert selected_hotel.status_code == 422

    response = client.post("/api/auth/register", json={
        "full_name": "New Customer",
        "email": "newcustomer@example.com",
        "phone": "+911112223333",
        "password": PASSWORD,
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
    assert profile.json()["hotel_id"] == 10
    assert client.get("/api/dashboard/summary", headers={
        "Authorization": f"Bearer {login.json()['access_token']}",
    }).status_code == 403

    with client.test_session() as db:
        activity = db.scalar(select(UserActivity).where(UserActivity.target_user_id == profile.json()["id"]))
        guest = db.scalar(select(Guest).where(Guest.account_user_id == profile.json()["id"]))
        assert activity and activity.actor_id is None
        assert guest and guest.hotel_id == 10


def test_admin_and_staff_accounts_can_sign_in_and_the_hotel_cannot_be_duplicated(portal_client):
    client = portal_client
    for account, role in (("admin@example.com", "admin"), ("frontdesk", "staff")):
        response = client.post("/api/auth/token", data={"username": account, "password": PASSWORD})
        assert response.status_code == 200
        profile = client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {response.json()['access_token']}",
        })
        assert profile.status_code == 200
        assert profile.json()["role"] == role

    second_hotel = client.post(
        "/api/hotels",
        headers=auth(client, "admin"),
        json={"name": "Second Hotel", "timezone": "UTC"},
    )
    assert second_hotel.status_code == 409

    escalation = client.post("/api/auth/register", json={
        "full_name": "Public Admin",
        "email": "public.admin@example.com",
        "phone": "+911112223334",
        "password": PASSWORD,
        "role": "admin",
    })
    assert escalation.status_code == 422
    assert client.post("/api/auth/register", json={
        "full_name": "Public Staff",
        "email": "public.staff@example.com",
        "phone": "+911112223335",
        "password": PASSWORD,
        "role": "staff",
    }).status_code == 422


def test_public_guest_registration_does_not_claim_existing_guest_profiles(portal_client):
    client = portal_client
    with client.test_session() as db:
        db.add(Guest(
            hotel_id=10,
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

    staff = client.post("/api/users", headers=auth(client, "manager"), json={
        **body, "email": "staff@example.com", "role": "staff",
    })
    admin = client.post("/api/users", headers=auth(client, "manager"), json={
        **body, "email": "newadmin@example.com", "role": "admin",
    })
    assert staff.status_code == admin.status_code == 201
    assert staff.json()["role"] == "staff"
    assert admin.json()["role"] == "admin"
    for account_name, role in (("staff@example.com", "staff"), ("newadmin@example.com", "admin")):
        account_login = client.post("/api/auth/token", data={
            "username": account_name,
            "password": PASSWORD,
        })
        assert account_login.status_code == 200
        profile = client.get("/api/auth/me", headers={
            "Authorization": f"Bearer {account_login.json()['access_token']}",
        })
        assert profile.status_code == 200 and profile.json()["role"] == role
    assert client.post("/api/users", headers=auth(client, "frontdesk"), json={
        **body, "email": "staff.escalation@example.com", "role": "admin",
    }).status_code == 403
    assert client.post("/api/users", json={
        **body, "email": "public.escalation@example.com", "role": "admin",
    }).status_code == 401
    assert client.post("/api/users", headers=auth(client, "manager"), json={
        **body, "email": "property.assignment@example.com", "hotel_id": 10,
    }).status_code == 422
    privilege_update = client.patch(
        f"/api/users/{account['id']}",
        headers=auth(client, "manager"),
        json={"role": "admin"},
    )
    assert privilege_update.status_code == 200 and privilege_update.json()["role"] == "admin"


def test_user_management_grants_document_review_only_to_staff(portal_client):
    client = portal_client
    body = {
        "full_name": "Review Staff",
        "email": "review.staff@example.com",
        "phone": "+911112223333",
        "password": PASSWORD,
        "role": "staff",
        "is_active": True,
        "can_review_documents": True,
    }
    created = client.post("/api/users", headers=auth(client, "manager"), json=body)
    assert created.status_code == 201, created.text
    assert created.json()["can_review_documents"] is True

    invalid_guest_permission = client.post("/api/users", headers=auth(client, "manager"), json={
        **body,
        "email": "review.guest@example.com",
        "role": "guest",
    })
    assert invalid_guest_permission.status_code == 422

    updated = client.patch(
        f"/api/users/{created.json()['id']}",
        headers=auth(client, "manager"),
        json={"can_review_documents": False},
    )
    assert updated.status_code == 200
    assert updated.json()["can_review_documents"] is False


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
    assert client.get("/api/documents/123", headers=auth(client)).status_code == 404
    assert client.get("/api/users", headers=auth(client, "frontdesk")).status_code == 403
    assert client.get("/api/admin/system-summary", headers=auth(client, "admin")).status_code == 404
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
        "agent_configured": False,
        "voice_turns_available": False,
        "execution_mode": None,
        "live_streaming_available": False,
    }
    assert client.post("/api/customer/voice/session", headers=auth(client)).status_code == 503


def test_hosted_sessions_share_one_hotel_agent_without_sharing_user_context(portal_client, monkeypatch):
    client = portal_client
    monkeypatch.setattr(settings, "fish_api_key", "fish-test-key")
    with client.test_session() as db:
        db.add(HotelVoiceAgent(
            hotel_id=10,
            fish_agent_id="harbor-agent",
            execution_mode="pipeline",
            asr_model="transcribe-2-pro",
            tts_model="s3-pro",
        ))
        db.commit()

    requested = []

    async def fake_create_session(self, agent_id, end_user_id):
        requested.append((agent_id, end_user_id))
        return {
            "session_id": f"session-{len(requested)}",
            "expires_at": "2026-12-30T10:00:00Z",
            "max_duration_seconds": 1800,
            "transport": "livekit",
            "livekit_url": "wss://livekit.example.test",
            "token": "short-lived-session-token",
        }

    monkeypatch.setattr(FishAudioAgentService, "create_session", fake_create_session)
    guest_one = client.post("/api/customer/voice/session", headers=auth(client))
    guest_two = client.post("/api/customer/voice/session", headers=auth(client, "guest2"))

    assert guest_one.status_code == guest_two.status_code == 200
    assert guest_one.json()["session_id"] == "session-1"
    assert guest_two.json()["session_id"] == "session-2"
    assert requested == [("harbor-agent", "10:4"), ("harbor-agent", "10:5")]
    with client.test_session() as db:
        calls = db.scalars(select(Call).order_by(Call.id)).all()
        assert [(call.hotel_id, call.user_id, call.provider_call_id) for call in calls] == [
            (10, 4, "fish:session-1"),
            (10, 5, "fish:session-2"),
        ]

    async def fake_get_session(self, session_id):
        return {
            "session_id": session_id,
            "agent_id": "harbor-agent",
            "status": "completed",
            "duration_seconds": 62,
            "items": [
                {"type": "message", "role": "user", "content": "Is breakfast included?"},
                {"type": "message", "role": "agent", "content": "Yes, breakfast is included."},
            ],
        }

    monkeypatch.setattr(FishAudioAgentService, "get_session", fake_get_session)
    cross_guest = client.post(
        "/api/customer/voice/sessions/session-1/complete",
        headers=auth(client, "guest2"),
    )
    assert cross_guest.status_code == 404
    completed = client.post(
        "/api/customer/voice/sessions/session-1/complete",
        headers=auth(client),
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert completed.json()["transcript_available"] is True
    transcript = client.get(
        f"/api/customer/calls/{completed.json()['call_id']}/transcript",
        headers=auth(client),
    )
    assert [item["speaker"] for item in transcript.json()["items"]] == ["guest", "assistant"]


def test_admin_publishes_the_single_hotel_agent(portal_client, monkeypatch):
    client = portal_client
    monkeypatch.setattr(settings, "fish_api_key", "fish-test-key")
    published = []

    async def fake_publish(self, agent_id, execution_mode, asr_model, tts_model, voice_id):
        published.append((agent_id, execution_mode, asr_model, tts_model, voice_id))

    async def fake_get_phone_number(self, phone_number_id):
        return {
            "phone_number_id": phone_number_id,
            "phone_number": "+14155550102",
            "agent_id": "harbor-agent",
            "status": "active",
        }

    monkeypatch.setattr(FishAudioAgentService, "publish_configuration", fake_publish)
    monkeypatch.setattr(FishAudioAgentService, "get_phone_number", fake_get_phone_number)
    config = {
        "fish_agent_id": "harbor-agent",
        "execution_mode": "realtime",
        "inbound_phone_number": "+14155550101",
        "fish_phone_number_id": "harbor-line",
        "asr_model": "transcribe-2-pro",
        "tts_model": "s3-pro",
        "voice_id": "harbor-voice",
    }
    response = client.put("/api/hotel/voice-agent", headers=auth(client, "manager"), json=config)
    assert response.status_code == 200
    assert response.json()["execution_mode"] == "realtime"
    assert published == [("harbor-agent", "realtime", "transcribe-2-pro", "s3-pro", "harbor-voice")]

    cross_hotel = client.put(
        "/api/hotel/voice-agent?hotel_id=20",
        headers=auth(client, "manager"),
        json={**config, "fish_agent_id": "different-agent", "inbound_phone_number": "+14155550201", "fish_phone_number_id": "hill-line"},
    )
    assert cross_hotel.status_code == 404


def test_hotel_cannot_bind_another_hotels_fish_phone_line(portal_client, monkeypatch):
    client = portal_client
    monkeypatch.setattr(settings, "fish_api_key", "fish-test-key")

    async def fake_get_phone_number(self, phone_number_id):
        return {
            "phone_number_id": phone_number_id,
            "phone_number": "+14155550202",
            "agent_id": "hill-agent",
            "status": "active",
        }

    async def should_not_publish(*args, **kwargs):
        pytest.fail("A mismatched Fish Audio phone must not be published.")

    monkeypatch.setattr(FishAudioAgentService, "get_phone_number", fake_get_phone_number)
    monkeypatch.setattr(FishAudioAgentService, "publish_configuration", should_not_publish)
    response = client.put(
        "/api/hotel/voice-agent",
        headers=auth(client, "manager"),
        json={
            "fish_agent_id": "harbor-agent",
            "execution_mode": "pipeline",
            "inbound_phone_number": "+14155550101",
            "fish_phone_number_id": "hill-line",
        },
    )

    assert response.status_code == 409
    assert "not bound to this hotel's agent" in response.json()["detail"]


def test_twilio_routes_only_by_signed_called_number(portal_client, monkeypatch):
    client = portal_client
    token = "test-token"
    monkeypatch.setattr(settings, "twilio_auth_token", token)
    monkeypatch.setattr(settings, "public_base_url", "https://hotel.example.test")
    with client.test_session() as db:
        db.add(HotelVoiceAgent(
            hotel_id=10,
            fish_agent_id="harbor-agent",
            execution_mode="pipeline",
            inbound_phone_number="+14155550101",
            fish_phone_number_id="harbor-line",
            fish_phone_number="+14155550102",
        ))
        db.commit()
    values = {"CallSid": "CA-harbor-call", "From": "+14155550000", "To": "+14155550101", "hotel_id": "999"}
    signature = RequestValidator(token).compute_signature(
        "https://hotel.example.test/api/telephony/incoming", values
    )
    response = client.post(
        "/api/telephony/incoming",
        data=values,
        headers={"X-Twilio-Signature": signature},
    )
    assert response.status_code == 200
    assert "<Number>+14155550102</Number>" in response.text
    assert 'action="https://hotel.example.test/api/telephony/dial-completed"' in response.text
    with client.test_session() as db:
        call = db.scalar(select(Call).where(Call.provider_call_id == "twilio:CA-harbor-call"))
        assert call.hotel_id == 10
        assert call.status == "in_progress"

    completion = {
        "CallSid": "CA-harbor-call",
        "To": "+14155550101",
        "DialCallStatus": "completed",
        "DialCallDuration": "84",
    }
    completion_signature = RequestValidator(token).compute_signature(
        "https://hotel.example.test/api/telephony/dial-completed", completion
    )
    completed = client.post(
        "/api/telephony/dial-completed",
        data=completion,
        headers={"X-Twilio-Signature": completion_signature},
    )
    assert completed.status_code == 200
    with client.test_session() as db:
        call = db.scalar(select(Call).where(Call.provider_call_id == "twilio:CA-harbor-call"))
        assert call.hotel_id == 10
        assert call.status == "completed"
        assert call.duration_seconds == 84

    unknown_number = {"CallSid": "CA-unknown", "From": "+14155550000", "To": "+14155550999", "hotel_id": "10"}
    unknown_signature = RequestValidator(token).compute_signature(
        "https://hotel.example.test/api/telephony/incoming", unknown_number
    )
    unknown = client.post(
        "/api/telephony/incoming",
        data=unknown_number,
        headers={"X-Twilio-Signature": unknown_signature},
    )
    assert unknown.status_code == 200
    assert "<Dial" not in unknown.text
