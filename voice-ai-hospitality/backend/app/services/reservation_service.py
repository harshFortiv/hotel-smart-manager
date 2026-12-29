from datetime import date
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Room, Reservation, Guest

class BookingError(ValueError): pass

def available_rooms(db: Session, hotel_id: int, check_in: date, check_out: date, room_type: str | None = None, guests_count: int = 1):
    if check_out <= check_in: raise BookingError("Check-out must be after check-in.")
    q = select(Room).where(Room.hotel_id == hotel_id, Room.active.is_(True), Room.capacity >= guests_count)
    if room_type: q = q.where(Room.room_type.ilike(room_type))
    rooms = db.scalars(q).all()
    booked_ids = db.scalars(select(Reservation.room_id).where(Reservation.hotel_id == hotel_id, Reservation.status.in_(["confirmed", "pending"]), Reservation.check_in < check_out, Reservation.check_out > check_in)).all()
    return [r for r in rooms if r.id not in set(booked_ids)]

def create_reservation(db: Session, payload):
    if payload.check_out <= payload.check_in: raise BookingError("Check-out must be after check-in.")
    guest = db.get(Guest, payload.guest_id)
    if not guest or guest.hotel_id != payload.hotel_id: raise BookingError("Guest profile not found for this hotel.")
    rooms = available_rooms(db, payload.hotel_id, payload.check_in, payload.check_out, payload.room_type, payload.guests_count)
    if not rooms: raise BookingError("No matching rooms are available for those dates.")
    room = rooms[0]
    nights = (payload.check_out - payload.check_in).days
    reservation = Reservation(reference=f"VH-{uuid4().hex[:8].upper()}", hotel_id=payload.hotel_id, guest_id=guest.id, room_id=room.id, check_in=payload.check_in, check_out=payload.check_out, guests_count=payload.guests_count, total_amount=room.price_per_night*nights, status="confirmed")
    db.add(reservation); db.commit(); db.refresh(reservation)
    return reservation
