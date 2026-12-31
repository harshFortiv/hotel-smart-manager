from datetime import datetime
from typing import Annotated
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db
from app.models import Call, Guest, StaffUser, Transcript, utcnow_naive
from app.schemas import (
    CallbackRequestCreate,
    CustomerProfileUpdate,
    ServiceRequestCreate,
    VoiceText,
)
from app.security import get_current_user, require_roles
from app.services.customer_service import (
    callback_to_dict,
    create_callback_request,
    create_service_request,
    find_service_request,
    get_customer_property,
    list_callbacks,
    list_service_requests,
    request_to_dict,
    update_service_request,
)
from app.services.document_storage import DocumentStorage, InvalidStorageKey, StorageObjectNotFound
from app.services.fish_audio import FishAudioNotConfigured, FishAudioService
from app.services.fish_audio_agents import FishAudioAgentError, FishAudioAgentService
from app.services.property_service import property_to_dict
from app.services.user_service import log_user_activity
from app.services.voice_agent_configuration import resolve_hotel_voice_agent
from app.services.voice_call_service import complete_hosted_call, create_hosted_call

router = APIRouter(tags=["customer portal"])
storage = DocumentStorage()
customer = require_roles("guest")


def _read_stored_file(key: str) -> bytes:
    try:
        return storage.read(key)
    except (InvalidStorageKey, StorageObjectNotFound) as exc:
        raise HTTPException(404, "Request attachment not found.") from exc


@router.get("/api/customer/property")
def customer_property(
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    return property_to_dict(db, get_customer_property(db, user))


@router.patch("/api/customer/profile")
def update_customer_profile(
    payload: CustomerProfileUpdate,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Provide at least one profile field to update.")
    if any(value is None for value in changes.values()):
        raise HTTPException(422, "Profile fields cannot be set to null.")
    for name, value in changes.items():
        setattr(user, name, value.strip() if value else value)
    user.updated_at = utcnow_naive()
    guest = db.scalar(select(Guest).where(Guest.account_user_id == user.id))
    if guest:
        guest.name = user.full_name or guest.name
        guest.phone = user.phone or guest.phone
    log_user_activity(db, user.id, user, "profile_updated", "Customer profile details updated.")
    db.commit()
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
    }


@router.post("/api/customer/requests", status_code=201)
def submit_service_request(
    category: Annotated[str, Form()],
    title: Annotated[str, Form()],
    description: Annotated[str, Form()],
    room_number: Annotated[str | None, Form()] = None,
    priority: Annotated[str, Form()] = "normal",
    preferred_service_time: Annotated[datetime | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    try:
        payload = ServiceRequestCreate.model_validate({
            "category": category,
            "title": title,
            "description": description,
            "room_number": room_number,
            "priority": priority,
            "preferred_service_time": preferred_service_time,
        })
    except ValidationError as exc:
        raise HTTPException(422, detail=exc.errors()) from exc
    request = create_service_request(db, storage, user, payload.model_dump(), file)
    return request_to_dict(request)


@router.get("/api/customer/requests")
def customer_requests(
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    rows = list_service_requests(db, hotel_id, user_id=user.id)
    return {"items": [request_to_dict(row) for row in rows]}


@router.get("/api/customer/requests/{request_id}")
def customer_request_detail(
    request_id: int,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    return request_to_dict(find_service_request(db, request_id, hotel_id, user.id))


@router.post("/api/customer/requests/{request_id}/cancel")
def cancel_customer_request(
    request_id: int,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    request = find_service_request(db, request_id, hotel_id, user.id)
    if request.status not in {"submitted", "acknowledged"}:
        raise HTTPException(409, "Only submitted or acknowledged requests can be cancelled by the customer.")
    return request_to_dict(update_service_request(
        db, request, user, "cancelled", "Cancelled by customer."
    ))


@router.get("/api/customer/requests/{request_id}/attachment")
def customer_request_attachment(
    request_id: int,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    request = find_service_request(db, request_id, hotel_id, user.id)
    if not request.attachment_key:
        raise HTTPException(404, "Request attachment not found.")
    return Response(
        _read_stored_file(request.attachment_key),
        media_type=request.attachment_mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(request.attachment_name or 'attachment')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/api/customer/callback-requests", status_code=201)
def request_callback(
    payload: CallbackRequestCreate,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    return callback_to_dict(create_callback_request(db, user, payload.model_dump()))


@router.get("/api/customer/callback-requests")
def my_callback_requests(
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    rows = list_callbacks(db, hotel_id, user_id=user.id)
    return {"items": [callback_to_dict(row) for row in rows]}


@router.get("/api/customer/calls")
def customer_calls(
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Call).options(selectinload(Call.transcripts)).where(
            Call.user_id == user.id,
            Call.hotel_id == get_customer_property(db, user).id,
        ).order_by(Call.created_at.desc()).limit(100)
    ).all()
    return {"items": [{
        "id": row.id,
        "created_at": row.created_at.isoformat(),
        "duration_seconds": row.duration_seconds,
        "intent": row.intent,
        "status": row.status,
        "handled_by": row.handled_by,
        "language": row.language,
        "summary": row.summary,
        "transcript_available": bool(row.transcripts),
    } for row in rows]}


@router.get("/api/customer/calls/{call_id}/transcript")
def customer_call_transcript(
    call_id: int,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    call = db.scalar(select(Call).where(
        Call.id == call_id,
        Call.user_id == user.id,
        Call.hotel_id == get_customer_property(db, user).id,
    ))
    if call is None:
        raise HTTPException(404, "Call not found.")
    entries = db.scalars(select(Transcript).where(
        Transcript.call_id == call.id,
    ).order_by(Transcript.created_at)).all()
    return {"call_id": call.id, "items": [
        {"speaker": entry.speaker, "message": entry.message, "created_at": entry.created_at.isoformat()}
        for entry in entries
    ]}


@router.get("/api/customer/voice/availability")
def voice_availability(user: StaffUser = Depends(customer), db: Session = Depends(get_db)):
    config = resolve_hotel_voice_agent(db, get_customer_property(db, user).id)
    return {
        "fish_audio_configured": bool(settings.fish_api_key),
        "agent_configured": config is not None,
        "voice_turns_available": bool(settings.fish_api_key and config),
        "execution_mode": config.execution_mode if config else None,
        "live_streaming_available": bool(settings.fish_api_key and config),
    }


@router.post("/api/customer/voice/session")
async def customer_voice_session(
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    config = resolve_hotel_voice_agent(db, hotel_id)
    if config is None:
        raise HTTPException(503, "A published Fish Audio agent is not configured for this hotel.")
    try:
        session = await FishAudioAgentService().create_session(
            config.fish_agent_id,
            end_user_id=f"{hotel_id}:{user.id}",
        )
    except FishAudioAgentError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    create_hosted_call(db, hotel_id, session["session_id"], config.fish_agent_id, user.id, user.phone)
    db.commit()
    return session


@router.post("/api/customer/voice/sessions/{session_id}/complete")
async def complete_customer_voice_session(
    session_id: str,
    user: StaffUser = Depends(customer),
    db: Session = Depends(get_db),
):
    hotel_id = get_customer_property(db, user).id
    call = db.scalar(select(Call).where(
        Call.provider_call_id == f"fish:{session_id}",
        Call.user_id == user.id,
        Call.hotel_id == hotel_id,
    ))
    if call is None:
        raise HTTPException(404, "Voice session not found.")
    try:
        detail = await FishAudioAgentService().get_session(session_id)
    except FishAudioAgentError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    if detail.get("agent_id") and detail["agent_id"] != call.fish_agent_id:
        raise HTTPException(502, "Fish Audio session does not match the hotel's configured agent.")
    complete_hosted_call(db, call, detail)
    db.commit()
    return {"call_id": call.id, "status": call.status, "transcript_available": bool(call.transcripts)}


@router.post("/api/customer/voice/transcribe")
async def customer_transcribe(
    audio: UploadFile = File(...),
    user: StaffUser = Depends(customer),
):
    content = await audio.read(settings.max_document_size_bytes + 1)
    if len(content) > settings.max_document_size_bytes:
        raise HTTPException(413, "Audio exceeds the configured upload-size limit.")
    try:
        text = await FishAudioService().transcribe(audio.filename or "voice.webm", content)
    except FishAudioNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Fish Audio transcription provider request failed.") from exc
    return {"text": text}


@router.post("/api/customer/voice/synthesize")
async def customer_synthesize(
    payload: VoiceText,
    user: StaffUser = Depends(customer),
):
    try:
        audio = await FishAudioService().synthesize(payload.text)
    except FishAudioNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Fish Audio synthesis provider request failed.") from exc
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, no-store"})
