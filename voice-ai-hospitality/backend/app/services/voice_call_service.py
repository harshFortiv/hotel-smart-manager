from sqlalchemy.orm import Session

from app.models import Call, Transcript


def create_hosted_call(
    db: Session,
    hotel_id: int,
    session_id: str,
    fish_agent_id: str,
    user_id: int,
    phone: str | None,
    guest_id: int | None = None,
) -> Call:
    call = Call(
        hotel_id=hotel_id,
        user_id=user_id,
        guest_id=guest_id,
        provider_call_id=f"fish:{session_id}",
        fish_agent_id=fish_agent_id,
        phone=phone,
        language="unknown",
        intent="unknown",
        status="in_progress",
        handled_by="ai",
        summary="Fish Audio hosted agent session.",
    )
    db.add(call)
    db.flush()
    return call


def complete_hosted_call(db: Session, call: Call, session: dict) -> None:
    call.status = "failed" if session.get("status") == "failed" else "completed"
    duration = session.get("duration_seconds")
    if isinstance(duration, int) and duration >= 0:
        call.duration_seconds = duration
    analysis = session.get("analysis")
    if isinstance(analysis, dict) and isinstance(analysis.get("summary"), str):
        call.summary = analysis["summary"][:5000]
    items = session.get("items")
    if not isinstance(items, list) or call.transcripts:
        return
    for item in items:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        content = item.get("content")
        role = item.get("role")
        if not isinstance(content, str) or role not in {"user", "assistant", "agent"}:
            continue
        db.add(Transcript(
            call_id=call.id,
            speaker="guest" if role == "user" else "assistant",
            message=content,
        ))
