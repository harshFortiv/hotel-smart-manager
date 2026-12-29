from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import Response
import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CallbackRequest, Call, Escalation, Guest, Hotel, KnowledgeDocument, Reservation, Room, ServiceRequest, StaffUser
from app.schemas import ChatRequest, EscalationCreate, EscalationUpdate, GuestCreate, HotelCreate, HotelProfileUpdate, KnowledgeCreate, ReservationCreate
from app.security import get_current_user, require_roles, require_staff, scoped_hotel_id
from app.services.fish_audio import FishAudioNotConfigured, FishAudioService
from app.services.llm_service import LLMNotConfigured
from app.services.orchestrator import handle_message
from app.services.reservation_service import BookingError, available_rooms, create_reservation
from app.services.property_service import property_to_dict

router = APIRouter(prefix="/api", dependencies=[Depends(require_staff)])


@router.post("/hotels", status_code=201)
def create_hotel(
    payload: HotelCreate,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "super_admin":
        raise HTTPException(403, "Only Super Admin can create hotels.")
    hotel = Hotel(name=payload.name.strip(), timezone=payload.timezone.strip())
    db.add(hotel)
    db.commit()
    db.refresh(hotel)
    return property_to_dict(db, hotel)


@router.get("/hotels")
def list_hotels(user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role != "super_admin":
        raise HTTPException(403, "Only Super Admin can list hotels.")
    return [{"id": hotel.id, "name": hotel.name, "timezone": hotel.timezone}
            for hotel in db.scalars(select(Hotel).order_by(Hotel.name)).all()]


@router.get("/hotel")
def current_hotel(
    hotel_id: int | None = None,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    hotel = db.get(Hotel, tenant_id)
    if hotel is None:
        raise HTTPException(404, "Hotel not found.")
    return property_to_dict(db, hotel)


@router.patch("/hotel")
def update_current_hotel(
    payload: HotelProfileUpdate,
    hotel_id: int | None = None,
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin")),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    hotel = db.get(Hotel, tenant_id)
    if hotel is None:
        raise HTTPException(404, "Hotel not found.")
    for name, value in payload.model_dump(exclude_unset=True).items():
        setattr(hotel, name, value)
    db.commit()
    db.refresh(hotel)
    return property_to_dict(db, hotel)


@router.get("/dashboard/summary")
def dashboard(
    hotel_id: int | None = None,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = scoped_hotel_id(user, hotel_id)
    today = date.today()
    return {
        "calls_today": db.scalar(
            select(func.count(Call.id)).where(
                Call.hotel_id == hotel_id,
                Call.created_at >= datetime.combine(today, time.min),
            )
        ) or 0,
        "reservations": db.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel_id)) or 0,
        "guests": db.scalar(select(func.count(Guest.id)).where(Guest.hotel_id == hotel_id)) or 0,
        "open_escalations": db.scalar(
            select(func.count(Escalation.id)).where(
                Escalation.hotel_id == hotel_id, Escalation.status == "open"
            )
        ) or 0,
        "open_service_requests": db.scalar(
            select(func.count(ServiceRequest.id)).where(
                ServiceRequest.hotel_id == hotel_id,
                ServiceRequest.status.in_(("submitted", "acknowledged", "in_progress", "waiting_for_guest")),
            )
        ) or 0,
        "open_callback_requests": db.scalar(
            select(func.count(CallbackRequest.id)).where(
                CallbackRequest.hotel_id == hotel_id,
                CallbackRequest.status.in_(("pending", "acknowledged")),
            )
        ) or 0,
    }


@router.get("/admin/system-summary")
def system_summary(
    user: StaffUser = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    hotels = db.scalars(select(Hotel).order_by(Hotel.name)).all()
    properties = []
    for hotel in hotels:
        properties.append({
            "id": hotel.id,
            "name": hotel.name,
            "guests": db.scalar(select(func.count(Guest.id)).where(Guest.hotel_id == hotel.id)) or 0,
            "reservations": db.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel.id)) or 0,
            "calls": db.scalar(select(func.count(Call.id)).where(Call.hotel_id == hotel.id)) or 0,
            "open_requests": db.scalar(select(func.count(ServiceRequest.id)).where(
                ServiceRequest.hotel_id == hotel.id,
                ServiceRequest.status.in_(("submitted", "acknowledged", "in_progress", "waiting_for_guest")),
            )) or 0,
        })
    return {
        "properties": len(hotels),
        "active_users": db.scalar(select(func.count(StaffUser.id)).where(
            StaffUser.active.is_(True),
            StaffUser.deleted_at.is_(None),
        )) or 0,
        "guests": db.scalar(select(func.count(Guest.id))) or 0,
        "reservations": db.scalar(select(func.count(Reservation.id))) or 0,
        "calls": db.scalar(select(func.count(Call.id))) or 0,
        "open_service_requests": db.scalar(select(func.count(ServiceRequest.id)).where(
            ServiceRequest.status.in_(("submitted", "acknowledged", "in_progress", "waiting_for_guest")),
        )) or 0,
        "properties_breakdown": properties,
    }


@router.post("/chat")
async def chat(payload: ChatRequest, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    hotel_id = scoped_hotel_id(user, payload.hotel_id)
    try:
        return await handle_message(
            db, hotel_id, payload.message, payload.session_id, payload.language, payload.guest_name, payload.phone
        )
    except LLMNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Configured LLM provider request failed.") from exc


@router.post("/voice/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    try:
        text = await FishAudioService().transcribe(audio.filename or "audio.wav", await audio.read())
    except FishAudioNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Fish Audio transcription provider request failed.") from exc
    return {"text": text}


@router.post("/voice/synthesize")
async def synthesize(payload: dict):
    text = str(payload.get("text", "")).strip()
    if not text:
        raise HTTPException(422, "text is required")
    try:
        audio = await FishAudioService().synthesize(text)
    except FishAudioNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Fish Audio synthesis provider request failed.") from exc
    return Response(audio, media_type="audio/mpeg", headers={"Content-Disposition": "inline; filename=response.mp3"})


@router.post("/guests")
def create_guest(payload: GuestCreate, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    hotel_id = scoped_hotel_id(user, payload.hotel_id)
    guest = Guest(**{**payload.model_dump(exclude={"hotel_id"}), "hotel_id": hotel_id})
    db.add(guest)
    db.commit()
    db.refresh(guest)
    return {
        "id": guest.id,
        "name": guest.name,
        "phone": guest.phone,
        "email": guest.email,
        "preferred_language": guest.preferred_language,
        "hotel_id": hotel_id,
    }


@router.get("/guests")
def list_guests(hotel_id: int | None = None, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = scoped_hotel_id(user, hotel_id)
    guests = db.scalars(select(Guest).where(Guest.hotel_id == tenant_id).order_by(Guest.id.desc())).all()
    return [
        {"id": guest.id, "name": guest.name, "phone": guest.phone, "email": guest.email,
         "preferred_language": guest.preferred_language}
        for guest in guests
    ]


@router.get("/rooms/availability")
def room_availability(
    check_in: date,
    check_out: date,
    hotel_id: int | None = None,
    room_type: str | None = None,
    guests_count: int = 1,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        rooms = available_rooms(db, scoped_hotel_id(user, hotel_id), check_in, check_out, room_type, guests_count)
    except BookingError as exc:
        raise HTTPException(422, str(exc))
    return [
        {"id": room.id, "room_number": room.room_number, "room_type": room.room_type,
         "price_per_night": room.price_per_night, "capacity": room.capacity}
        for room in rooms
    ]


@router.post("/reservations")
def book(payload: ReservationCreate, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = scoped_hotel_id(user, payload.hotel_id)
    try:
        reservation = create_reservation(
            db, payload.model_copy(update={"hotel_id": tenant_id})
        )
    except BookingError as exc:
        raise HTTPException(409, str(exc))
    return {
        "id": reservation.id,
        "reference": reservation.reference,
        "room_id": reservation.room_id,
        "check_in": reservation.check_in,
        "check_out": reservation.check_out,
        "total_amount": reservation.total_amount,
        "status": reservation.status,
    }


@router.get("/reservations")
def list_reservations(hotel_id: int | None = None, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = scoped_hotel_id(user, hotel_id)
    rows = db.scalars(
        select(Reservation).where(Reservation.hotel_id == tenant_id).order_by(Reservation.created_at.desc())
    ).all()
    return [
        {"id": row.id, "reference": row.reference, "guest": row.guest.name, "room": row.room.room_number,
         "room_type": row.room.room_type, "check_in": str(row.check_in), "check_out": str(row.check_out),
         "status": row.status, "total_amount": row.total_amount}
        for row in rows
    ]


@router.get("/calls")
def list_calls(hotel_id: int | None = None, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = scoped_hotel_id(user, hotel_id)
    rows = db.scalars(
        select(Call).where(Call.hotel_id == tenant_id).order_by(Call.created_at.desc()).limit(100)
    ).all()
    return [
        {"id": row.id, "phone": row.phone, "language": row.language, "intent": row.intent, "status": row.status,
         "summary": row.summary, "created_at": row.created_at.isoformat()}
        for row in rows
    ]


@router.post("/escalations")
def create_escalation(
    payload: EscalationCreate,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = scoped_hotel_id(user, payload.hotel_id)
    item = Escalation(**{**payload.model_dump(exclude={"hotel_id"}), "hotel_id": hotel_id})
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "reason": item.reason, "priority": item.priority, "status": item.status}


@router.get("/escalations")
def list_escalations(hotel_id: int | None = None, user: StaffUser = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = scoped_hotel_id(user, hotel_id)
    rows = db.scalars(
        select(Escalation).where(Escalation.hotel_id == tenant_id).order_by(Escalation.created_at.desc())
    ).all()
    return [
        {"id": row.id, "reason": row.reason, "guest_name": row.guest_name, "phone": row.phone,
         "priority": row.priority, "status": row.status, "notes": row.notes,
         "created_at": row.created_at.isoformat()}
        for row in rows
    ]


@router.patch("/escalations/{escalation_id}")
def update_escalation(
    escalation_id: int,
    payload: EscalationUpdate,
    hotel_id: int | None = None,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = scoped_hotel_id(user, hotel_id)
    item = db.scalar(select(Escalation).where(Escalation.id == escalation_id, Escalation.hotel_id == hotel_id))
    if not item:
        raise HTTPException(404, "Escalation not found.")
    item.status = payload.status
    db.commit()
    return {"id": item.id, "status": item.status}


@router.post("/knowledge")
def add_knowledge(
    payload: KnowledgeCreate,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = scoped_hotel_id(user, payload.hotel_id)
    item = KnowledgeDocument(**{**payload.model_dump(exclude={"hotel_id"}), "hotel_id": hotel_id})
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "title": item.title, "category": item.category}


@router.get("/knowledge")
def list_knowledge(
    hotel_id: int | None = None,
    user: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    documents = db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.hotel_id == tenant_id)).all()
    return [{"id": row.id, "title": row.title, "content": row.content, "category": row.category} for row in documents]
