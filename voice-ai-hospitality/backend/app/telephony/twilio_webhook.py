from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from twilio.request_validator import RequestValidator

from app.config import settings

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
async def incoming_call(request: Request):
    await validate_twilio_request(request)
    action = settings.public_base_url.rstrip("/") + "/api/telephony/gather"
    gather = (
        f'<Gather input="speech" language="en-IN" action="{action}" method="POST" timeout="5">'
        "<Say>Welcome. How may we assist you?</Say></Gather>"
    )
    xml = f'<?xml version="1.0" encoding="UTF-8"?><Response>{gather}<Say>We did not hear a response. Please call again.</Say></Response>'
    return Response(xml, media_type="application/xml")


@router.post("/gather")
async def gather(request: Request):
    await validate_twilio_request(request)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Say>Our call assistant is not configured for this number. "
        "Please contact the hotel directly.</Say></Response>"
    )
    return Response(xml, media_type="application/xml")
