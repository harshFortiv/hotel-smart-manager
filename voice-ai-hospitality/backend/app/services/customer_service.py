import secrets
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import (
    CallbackRequest,
    Hotel,
    RequestHistory,
    Room,
    ServiceRequest,
    StaffUser,
    utcnow_naive,
)
from app.services.document_service import validate_document
from app.services.document_storage import DocumentStorage

REQUEST_TRANSITIONS = {
    "submitted": {"acknowledged", "in_progress", "waiting_for_guest", "resolved", "cancelled"},
    "acknowledged": {"in_progress", "waiting_for_guest", "resolved", "cancelled"},
    "in_progress": {"acknowledged", "waiting_for_guest", "resolved"},
    "waiting_for_guest": {"in_progress", "resolved"},
    "resolved": set(),
    "cancelled": set(),
}


def _require_customer_property(user: StaffUser) -> int:
    if user.role != "guest" or user.hotel_id is None:
        raise HTTPException(403, "A customer account assigned to a property is required.")
    return user.hotel_id


def get_customer_property(db: Session, user: StaffUser) -> Hotel:
    hotel_id = _require_customer_property(user)
    hotel = db.get(Hotel, hotel_id)
    if hotel is None:
        raise HTTPException(404, "Property not found.")
    return hotel


def request_to_dict(request: ServiceRequest) -> dict:
    return {
        "id": request.id,
        "request_number": request.request_number,
        "user_id": request.user_id,
        "user_name": request.user.full_name if request.user else None,
        "hotel_id": request.hotel_id,
        "category": request.category,
        "title": request.title,
        "description": request.description,
        "room_number": request.room_number,
        "priority": request.priority,
        "status": request.status,
        "assigned_staff_id": request.assigned_staff_id,
        "assigned_staff_name": request.assigned_staff.full_name if request.assigned_staff else None,
        "preferred_service_time": request.preferred_service_time.isoformat() if request.preferred_service_time else None,
        "attachment_name": request.attachment_name,
        "created_at": request.created_at.isoformat(),
        "updated_at": request.updated_at.isoformat(),
        "resolved_at": request.resolved_at.isoformat() if request.resolved_at else None,
        "history": [
            {
                "previous_status": event.previous_status,
                "new_status": event.new_status,
                "updated_by": event.updated_by,
                "notes": event.notes,
                "created_at": event.created_at.isoformat(),
            }
            for event in request.history
        ],
    }


def create_service_request(
    db: Session,
    storage: DocumentStorage,
    user: StaffUser,
    data: dict,
    file: UploadFile | None,
) -> ServiceRequest:
    hotel_id = _require_customer_property(user)
    preferred_service_time = data.get("preferred_service_time")
    if preferred_service_time and preferred_service_time.tzinfo is not None:
        preferred_service_time = preferred_service_time.astimezone(timezone.utc).replace(tzinfo=None)
    if preferred_service_time and preferred_service_time < utcnow_naive():
        raise HTTPException(422, "Preferred service time must be in the future.")
    room_number = data.get("room_number")
    if room_number:
        room = db.scalar(select(Room).where(
            Room.hotel_id == hotel_id,
            Room.room_number == room_number.strip(),
            Room.active.is_(True),
        ))
        if room is None:
            raise HTTPException(422, "Room number is not valid for this property.")

    attachment_key = None
    attachment_name = None
    attachment_mime_type = None
    if file is not None and file.filename:
        content = file.file.read(settings.max_document_size_bytes + 1)
        if len(content) > settings.max_document_size_bytes:
            raise HTTPException(413, "Attachment exceeds the configured file-size limit.")
        suffix, attachment_mime_type = validate_document(content, file.filename, file.content_type)
        attachment_key = storage.save(content, suffix, namespace="service-requests")
        attachment_name = Path(file.filename.replace("\\", "/")).name[:255]

    now = utcnow_naive()
    request = ServiceRequest(
        request_number=f"SR-{secrets.token_hex(5).upper()}",
        user_id=user.id,
        hotel_id=hotel_id,
        category=data["category"],
        title=data["title"].strip(),
        description=data["description"].strip(),
        room_number=room_number.strip() if room_number else None,
        priority=data.get("priority", "normal"),
        status="submitted",
        attachment_key=attachment_key,
        attachment_name=attachment_name,
        attachment_mime_type=attachment_mime_type,
        preferred_service_time=preferred_service_time,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(request)
        db.flush()
        db.add(RequestHistory(
            request_id=request.id,
            previous_status=None,
            new_status="submitted",
            updated_by=user.id,
            notes="Request submitted by customer.",
            created_at=now,
        ))
        db.commit()
        db.refresh(request)
    except Exception:
        db.rollback()
        if attachment_key:
            storage.delete(attachment_key)
        raise
    return request


def find_service_request(
    db: Session,
    request_id: int,
    hotel_id: int,
    user_id: int | None = None,
) -> ServiceRequest:
    query = select(ServiceRequest).options(
        selectinload(ServiceRequest.history),
        selectinload(ServiceRequest.assigned_staff),
    ).where(ServiceRequest.id == request_id, ServiceRequest.hotel_id == hotel_id)
    if user_id is not None:
        query = query.where(ServiceRequest.user_id == user_id)
    request = db.scalar(query)
    if request is None:
        raise HTTPException(404, "Service request not found.")
    return request


def list_service_requests(
    db: Session,
    hotel_id: int,
    user_id: int | None = None,
    status: str | None = None,
) -> list[ServiceRequest]:
    query = select(ServiceRequest).options(
        selectinload(ServiceRequest.history),
        selectinload(ServiceRequest.assigned_staff),
    ).where(ServiceRequest.hotel_id == hotel_id)
    if user_id is not None:
        query = query.where(ServiceRequest.user_id == user_id)
    if status:
        query = query.where(ServiceRequest.status == status)
    return list(db.scalars(query.order_by(ServiceRequest.created_at.desc()).limit(200)).all())


def update_service_request(
    db: Session,
    request: ServiceRequest,
    actor: StaffUser,
    status: str,
    notes: str | None = None,
    assigned_staff_id: int | None = None,
    assignment_requested: bool = False,
) -> ServiceRequest:
    status_changed = status != request.status
    if status_changed and status not in REQUEST_TRANSITIONS.get(request.status, set()):
        raise HTTPException(409, f"Request cannot transition from {request.status} to {status}.")
    if not status_changed and not assignment_requested:
        raise HTTPException(409, "Provide a status change or an assignment update.")
    if not status_changed and request.status in {"resolved", "cancelled"} and assignment_requested:
        raise HTTPException(409, "A closed request cannot be reassigned.")
    assignment_note = None
    if assignment_requested and assigned_staff_id is not None:
        staff = db.scalar(select(StaffUser).where(
            StaffUser.id == assigned_staff_id,
            StaffUser.hotel_id == request.hotel_id,
            StaffUser.active.is_(True),
            StaffUser.deleted_at.is_(None),
            StaffUser.role.in_(("hotel_admin", "receptionist")),
        ))
        if staff is None:
            raise HTTPException(422, "Assigned staff member must be active and belong to this property.")
        request.assigned_staff_id = staff.id
        assignment_note = f"Assigned to {staff.full_name or staff.username}."
    elif assignment_requested:
        request.assigned_staff_id = None
        assignment_note = "Assignment cleared."
    previous_status = request.status
    now = utcnow_naive()
    request.status = status
    request.updated_at = now
    if status_changed:
        request.resolved_at = now if status == "resolved" else None
    db.add(RequestHistory(
        request_id=request.id,
        previous_status=previous_status,
        new_status=status,
        updated_by=actor.id,
        notes=notes or assignment_note,
        created_at=now,
    ))
    db.commit()
    return find_service_request(db, request.id, request.hotel_id)


def create_callback_request(db: Session, user: StaffUser, data: dict) -> CallbackRequest:
    hotel_id = _require_customer_property(user)
    if not user.phone:
        raise HTTPException(422, "Add a registered phone number to your profile before requesting a callback.")
    callback = CallbackRequest(
        user_id=user.id,
        hotel_id=hotel_id,
        phone_number=user.phone,
        preferred_time=data["preferred_time"].strip(),
        reason=data["reason"].strip(),
        status="pending",
    )
    db.add(callback)
    db.commit()
    db.refresh(callback)
    return callback


def callback_to_dict(callback: CallbackRequest) -> dict:
    return {
        "id": callback.id,
        "user_id": callback.user_id,
        "hotel_id": callback.hotel_id,
        "phone_number": callback.phone_number,
        "preferred_time": callback.preferred_time,
        "reason": callback.reason,
        "status": callback.status,
        "created_at": callback.created_at.isoformat(),
        "user_name": callback.user.full_name if callback.user else None,
    }


def list_callbacks(db: Session, hotel_id: int, user_id: int | None = None) -> list[CallbackRequest]:
    query = select(CallbackRequest).options(selectinload(CallbackRequest.user)).where(
        CallbackRequest.hotel_id == hotel_id,
    )
    if user_id is not None:
        query = query.where(CallbackRequest.user_id == user_id)
    return list(db.scalars(query.order_by(CallbackRequest.created_at.desc()).limit(200)).all())


def update_callback(db: Session, callback: CallbackRequest, status: str) -> CallbackRequest:
    allowed = {
        "pending": {"acknowledged", "completed", "cancelled"},
        "acknowledged": {"completed", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    }
    if status not in allowed.get(callback.status, set()):
        raise HTTPException(409, f"Callback request cannot transition from {callback.status} to {status}.")
    callback.status = status
    db.commit()
    db.refresh(callback)
    return callback
