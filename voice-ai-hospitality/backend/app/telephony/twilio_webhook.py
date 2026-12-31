from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.request_validator import RequestValidator

from app.config import settings
from app.database import get_db
from app.models import Call, Guest
from app.services.voice_agent_configuration import resolve_inbound_voice_agent

router = APIRouter(prefix="/api/telephony", tags=["telephony"])


async def validate_twilio_request(request: Request) -> dict:
    if not settings.twilio_auth_token:
        raise HTTPException(503, "TWILIO_AUTH_TOKEN is not configured; telephony webhooks are disabled.")
    if not settings.public_base_url:
        raise HTTPException(503, "PUBLIC_BASE_URL is not configured; telephony webhooks are disabled.")
    signature = request.headers.get("X-Twilio-Signature")
    form = await request.form()
    callback_url = settings.public_base_url.rstrip("/") + request.url.path
    if request.url.query:
        callback_url += "?" + request.url.query
    if not signature or not RequestValidator(settings.twilio_auth_token).validate(
        callback_url, form, signature
    ):
        raise HTTPException(403, "Invalid telephony webhook signature.")
    return form


@router.post("/incoming")
async def incoming_call(request: Request, db: Session = Depends(get_db)):
    form = await validate_twilio_request(request)
    config = resolve_inbound_voice_agent(db, form.get("To"))
    if config is None or not config.fish_phone_number:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Say>This hotel's call assistant is not configured. "
            "Please contact the hotel directly.</Say></Response>"
        )
        return Response(xml, media_type="application/xml")
    call_sid = form.get("CallSid")
    if call_sid:
        call = db.scalar(select(Call).where(Call.provider_call_id == f"twilio:{call_sid}"))
        if call is None:
            phone = form.get("From")
            guest = db.scalar(select(Guest).where(
                Guest.hotel_id == config.hotel_id,
                Guest.phone == phone,
            )) if phone else None
            db.add(Call(
                hotel_id=config.hotel_id,
                guest_id=guest.id if guest else None,
                user_id=guest.account_user_id if guest else None,
                provider_call_id=f"twilio:{call_sid}",
                fish_agent_id=config.fish_agent_id,
                phone=phone,
                language="unknown",
                intent="unknown",
                status="in_progress",
                handled_by="ai",
                summary="Inbound Fish Audio hosted-agent call.",
            ))
            db.commit()
        elif call.hotel_id != config.hotel_id:
            raise HTTPException(409, "The telephony call ID is already assigned to another hotel.")
    target = escape(config.fish_phone_number)
    callback = escape(settings.public_base_url.rstrip("/") + "/api/telephony/dial-completed")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Response><Dial timeout="30" action="{callback}" method="POST">'
        f"<Number>{target}</Number></Dial></Response>"
    )
    return Response(xml, media_type="application/xml")


@router.post("/dial-completed")
async def dial_completed(request: Request, db: Session = Depends(get_db)):
    form = await validate_twilio_request(request)
    call_sid = form.get("CallSid")
    call = db.scalar(select(Call).where(Call.provider_call_id == f"twilio:{call_sid}")) if call_sid else None
    if call is None:
        raise HTTPException(404, "Telephony call not found.")
    call.status = "completed" if form.get("DialCallStatus") == "completed" else "failed"
    duration = form.get("DialCallDuration")
    if duration and duration.isdigit():
        call.duration_seconds = int(duration)
    db.commit()
    if call.status == "failed":
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response><Say>The call assistant is unavailable. Please contact the hotel directly.</Say></Response>"
        )
        return Response(xml, media_type="application/xml")
    return Response('<?xml version="1.0" encoding="UTF-8"?><Response/>', media_type="application/xml")


@router.post("/gather")
async def gather(request: Request):
    await validate_twilio_request(request)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Say>Our call assistant is not configured for this number. "
        "Please contact the hotel directly.</Say></Response>"
    )
    return Response(xml, media_type="application/xml")
