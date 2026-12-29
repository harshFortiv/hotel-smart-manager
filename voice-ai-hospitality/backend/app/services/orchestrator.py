from sqlalchemy.orm import Session
from app.services.knowledge_service import retrieve
from app.services.llm_service import LLMService
from app.models import Call, Transcript, Escalation

llm = LLMService()
SENSITIVE = ("emergency", "medical", "fire", "police", "accident", "payment dispute", "manager", "human", "complaint", "harassment")

async def handle_message(
    db: Session,
    hotel_id: int,
    message: str,
    session_id: str,
    language: str = "auto",
    guest_name=None,
    phone=None,
    user_id: int | None = None,
    guest_id: int | None = None,
):
    docs = retrieve(db, hotel_id, message)
    context = "\n".join(f"{d.title}: {d.content}" for d in docs)
    intent = "room_booking" if any(x in message.lower() for x in ("book", "reservation", "room", "booking")) else "hotel_enquiry"
    reply = await llm.respond(message, context, language)
    needs_human = any(term in message.lower() for term in SENSITIVE)
    call = Call(
        hotel_id=hotel_id,
        guest_id=guest_id,
        user_id=user_id,
        phone=phone,
        language=language,
        intent=intent,
        status="escalated" if needs_human else "completed",
        handled_by="ai",
        summary=f"Session {session_id}: {message[:240]}",
    )
    db.add(call); db.flush()
    db.add_all([Transcript(call_id=call.id, speaker="guest", message=message), Transcript(call_id=call.id, speaker="assistant", message=reply)])
    if needs_human:
        db.add(Escalation(hotel_id=hotel_id, call_id=call.id, guest_name=guest_name, phone=phone, reason="Sensitive request or human assistance requested", priority="high" if any(x in message.lower() for x in ("emergency", "medical", "fire", "police")) else "normal", notes=message))
    db.commit()
    return {"reply": reply, "intent": intent, "escalated": needs_human, "call_id": call.id, "knowledge_sources": [d.title for d in docs]}
