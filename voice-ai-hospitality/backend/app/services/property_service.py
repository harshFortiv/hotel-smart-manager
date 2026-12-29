from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Hotel, Room


def property_to_dict(db: Session, hotel: Hotel) -> dict:
    room_categories = hotel.room_categories or list(db.scalars(
        select(Room.room_type)
        .where(Room.hotel_id == hotel.id, Room.active.is_(True))
        .distinct()
        .order_by(Room.room_type)
    ).all())
    return {
        "id": hotel.id,
        "name": hotel.name,
        "timezone": hotel.timezone,
        "address": hotel.address,
        "location": hotel.location,
        "description": hotel.description,
        "contact_phone": hotel.contact_phone,
        "contact_email": hotel.contact_email,
        "image_url": hotel.image_url,
        "images": hotel.images or [],
        "amenities": hotel.amenities or [],
        "room_categories": room_categories,
        "check_in_time": hotel.check_in_time,
        "check_out_time": hotel.check_out_time,
        "restaurant_name": hotel.restaurant_name,
        "restaurant_info": hotel.restaurant_info,
        "facilities": hotel.facilities or [],
        "services": hotel.services or [],
    }
