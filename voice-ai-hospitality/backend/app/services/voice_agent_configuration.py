from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Hotel, HotelVoiceAgent


@dataclass(frozen=True)
class ResolvedVoiceAgent:
    hotel_id: int
    fish_agent_id: str
    execution_mode: str
    inbound_phone_number: str | None
    fish_phone_number_id: str | None
    fish_phone_number: str | None
    asr_model: str
    tts_model: str
    voice_id: str | None


def _from_row(row: HotelVoiceAgent) -> ResolvedVoiceAgent:
    return ResolvedVoiceAgent(
        hotel_id=row.hotel_id,
        fish_agent_id=row.fish_agent_id,
        execution_mode=row.execution_mode,
        inbound_phone_number=row.inbound_phone_number,
        fish_phone_number_id=row.fish_phone_number_id,
        fish_phone_number=row.fish_phone_number,
        asr_model=row.asr_model,
        tts_model=row.tts_model,
        voice_id=row.voice_id,
    )


def resolve_hotel_voice_agent(db: Session, hotel_id: int) -> ResolvedVoiceAgent | None:
    if db.get(Hotel, hotel_id) is None:
        return None
    row = db.get(HotelVoiceAgent, hotel_id)
    if row is not None:
        return _from_row(row)
    if not settings.fish_agent_id or db.scalar(select(func.count(Hotel.id))) != 1:
        return None
    return ResolvedVoiceAgent(
        hotel_id=hotel_id,
        fish_agent_id=settings.fish_agent_id,
        execution_mode=settings.fish_agent_mode,
        inbound_phone_number=settings.twilio_phone_number or None,
        fish_phone_number_id=None,
        fish_phone_number=settings.fish_phone_number or None,
        asr_model=settings.fish_asr_model,
        tts_model=settings.fish_tts_model,
        voice_id=settings.fish_voice_id or None,
    )


def resolve_inbound_voice_agent(db: Session, called_number: str | None) -> ResolvedVoiceAgent | None:
    if not called_number:
        return None
    row = db.scalar(
        select(HotelVoiceAgent).where(HotelVoiceAgent.inbound_phone_number == called_number)
    )
    if row is not None:
        return _from_row(row)
    if (
        settings.fish_agent_id
        and settings.twilio_phone_number == called_number
        and db.scalar(select(func.count(Hotel.id))) == 1
    ):
        return resolve_hotel_voice_agent(db, db.scalar(select(Hotel.id)))
    return None


def voice_agent_to_dict(config: ResolvedVoiceAgent | HotelVoiceAgent) -> dict:
    return {
        "hotel_id": config.hotel_id,
        "fish_agent_id": config.fish_agent_id,
        "execution_mode": config.execution_mode,
        "inbound_phone_number": config.inbound_phone_number,
        "fish_phone_number_id": config.fish_phone_number_id,
        "fish_phone_number": config.fish_phone_number,
        "asr_model": config.asr_model,
        "tts_model": config.tts_model,
        "voice_id": config.voice_id,
    }
