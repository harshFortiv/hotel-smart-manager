from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    CallbackRequest,
    Call,
    Guest,
    GuestDocument,
    Reservation,
    ServiceRequest,
    StaffUser,
    UserActivity,
    utcnow_naive,
)
from app.security import hash_password

MANAGEABLE_ROLES = {"hotel_admin", "receptionist", "document_reviewer", "guest"}


def log_user_activity(
    db: Session,
    actor_id: int | None,
    target: StaffUser,
    action: str,
    details: str | None = None,
) -> None:
    db.add(UserActivity(
        actor_id=actor_id,
        target_user_id=target.id,
        hotel_id=target.hotel_id,
        action=action,
        details=details,
    ))


def user_to_dict(user: StaffUser) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name or user.username,
        "email": user.email,
        "phone": user.phone,
        "username": user.username,
        "role": user.role,
        "hotel_id": user.hotel_id,
        "is_active": user.active,
        "created_at": user.created_at.isoformat(),
        "updated_at": user.updated_at.isoformat(),
        "deleted_at": user.deleted_at.isoformat() if user.deleted_at else None,
    }


def list_users(
    db: Session,
    hotel_id: int | None,
    role: str | None,
    active: bool | None,
    search: str | None,
    offset: int,
    limit: int,
) -> list[StaffUser]:
    query = select(StaffUser).where(StaffUser.deleted_at.is_(None), StaffUser.role != "super_admin")
    if hotel_id is not None:
        query = query.where(StaffUser.hotel_id == hotel_id)
    if role:
        query = query.where(StaffUser.role == role)
    if active is not None:
        query = query.where(StaffUser.active == active)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(or_(
            StaffUser.full_name.ilike(term),
            StaffUser.email.ilike(term),
            StaffUser.phone.ilike(term),
            StaffUser.username.ilike(term),
        ))
    return list(db.scalars(query.order_by(StaffUser.created_at.desc()).offset(offset).limit(limit)).all())


def _ensure_manageable(actor: StaffUser, target: StaffUser | None, hotel_id: int) -> None:
    if actor.role == "hotel_admin" and hotel_id != actor.hotel_id:
        raise HTTPException(404, "Property not found.")
    if target is not None:
        if target.role == "super_admin":
            raise HTTPException(403, "Super Admin accounts cannot be managed from User Management.")
        if actor.id == target.id and actor.role != "super_admin":
            raise HTTPException(403, "You cannot change your own account permissions.")
        if actor.role == "hotel_admin" and target.hotel_id != actor.hotel_id:
            raise HTTPException(404, "User not found.")
        if actor.role == "hotel_admin" and target.role == "hotel_admin":
            raise HTTPException(403, "Hotel Admin accounts can only be managed by a Super Admin.")


def create_user(db: Session, actor: StaffUser | None, data: dict, hotel_id: int) -> StaffUser:
    role = data["role"]
    if role not in MANAGEABLE_ROLES:
        raise HTTPException(422, "This role cannot be assigned through User Management.")
    if actor is None and role != "guest":
        raise HTTPException(403, "Public registration is limited to guest accounts.")
    if actor and actor.role == "hotel_admin" and role == "hotel_admin":
        raise HTTPException(403, "Hotel Admin accounts can only be created by a Super Admin.")
    if actor:
        _ensure_manageable(actor, None, hotel_id)
    email = data["email"].strip().lower()
    if db.scalar(select(StaffUser.id).where(StaffUser.email == email)):
        raise HTTPException(409, "An account with this email already exists.")
    username = email if len(email) <= 120 else f"user-{uuid4().hex}"
    user = StaffUser(
        username=username,
        full_name=data["full_name"].strip(),
        email=email,
        phone=data["phone"].strip(),
        password_hash=hash_password(data["password"]),
        role=role,
        hotel_id=hotel_id,
        active=data.get("is_active", True),
    )
    try:
        db.add(user)
        db.flush()
        if role == "guest":
            guest = db.scalar(select(Guest).where(
                Guest.hotel_id == hotel_id,
                func.lower(Guest.email) == email,
            ).limit(1))
            if guest and guest.account_user_id is not None:
                raise HTTPException(409, "This guest profile is already linked to an account.")
            if guest is None:
                guest = Guest(
                    hotel_id=hotel_id,
                    name=user.full_name or email,
                    email=email,
                    phone=user.phone or "",
                    account_user_id=user.id,
                )
                db.add(guest)
            else:
                guest.account_user_id = user.id
                guest.name = user.full_name or guest.name
                guest.phone = user.phone or guest.phone
        log_user_activity(db, actor.id if actor else None, user, "created", f"Created {role} account.")
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "The account email or guest profile is already in use.") from exc
    db.refresh(user)
    return user


def register_guest(db: Session, data: dict, hotel_id: int) -> StaffUser:
    email = data["email"].strip().lower()
    existing_guest = db.scalar(select(Guest.id).where(
        Guest.hotel_id == hotel_id,
        func.lower(Guest.email) == email,
    ).limit(1))
    if existing_guest:
        raise HTTPException(
            409,
            "This email already has a guest profile. Contact the property to connect your account.",
        )
    return create_user(db, None, {**data, "role": "guest", "is_active": True}, hotel_id)


def update_user(db: Session, actor: StaffUser, target: StaffUser, changes: dict) -> StaffUser:
    hotel_id = changes.get("hotel_id", target.hotel_id)
    if hotel_id is None:
        raise HTTPException(422, "A property assignment is required.")
    if any(field in changes and changes[field] is None for field in ("full_name", "email", "phone", "password", "role", "hotel_id", "is_active")):
        raise HTTPException(422, "Account fields cannot be set to null.")
    _ensure_manageable(actor, target, hotel_id)
    if "role" in changes and changes["role"] not in MANAGEABLE_ROLES:
        raise HTTPException(422, "This role cannot be assigned through User Management.")
    if actor.role == "hotel_admin" and changes.get("role") == "hotel_admin":
        raise HTTPException(403, "Hotel Admin accounts can only be assigned by a Super Admin.")
    if hotel_id != target.hotel_id and (target.role == "guest" or changes.get("role") == "guest"):
        guest_profile = db.scalar(select(Guest).where(Guest.account_user_id == target.id))
        if guest_profile:
            has_history = any((
                db.scalar(select(Reservation.id).where(Reservation.guest_id == guest_profile.id).limit(1)),
                db.scalar(select(GuestDocument.id).where(GuestDocument.guest_id == guest_profile.id).limit(1)),
                db.scalar(select(ServiceRequest.id).where(ServiceRequest.user_id == target.id).limit(1)),
                db.scalar(select(Call.id).where(Call.user_id == target.id).limit(1)),
                db.scalar(select(CallbackRequest.id).where(CallbackRequest.user_id == target.id).limit(1)),
            ))
            if has_history:
                raise HTTPException(409, "A customer with requests, calls, reservations, or documents cannot be reassigned to another property.")
    if "email" in changes:
        email = changes["email"].strip().lower()
        duplicate = db.scalar(select(StaffUser.id).where(StaffUser.email == email, StaffUser.id != target.id))
        if duplicate:
            raise HTTPException(409, "An account with this email already exists.")
        changes["email"] = email
    previous_role = target.role
    for field in ("full_name", "email", "phone", "hotel_id", "is_active"):
        key = "active" if field == "is_active" else field
        if field in changes:
            setattr(target, key, changes[field])
    if "password" in changes:
        target.password_hash = hash_password(changes["password"])
    if "role" in changes:
        target.role = changes["role"]
    if target.role == "guest":
        if not target.email or not target.phone or not target.full_name:
            raise HTTPException(422, "Customer accounts require a full name, email address, and phone number.")
        guest = db.scalar(select(Guest).where(Guest.account_user_id == target.id))
        if guest is None:
            guest = db.scalar(select(Guest).where(
                Guest.hotel_id == target.hotel_id,
                func.lower(Guest.email) == target.email.lower(),
            ).limit(1))
            if guest and guest.account_user_id not in (None, target.id):
                raise HTTPException(409, "This guest profile is already linked to another account.")
            if guest is None:
                guest = Guest(
                    hotel_id=target.hotel_id,
                    name=target.full_name or target.email or target.username,
                    email=target.email,
                    phone=target.phone or "",
                )
                db.add(guest)
            guest.account_user_id = target.id
        guest.hotel_id = target.hotel_id
        guest.name = target.full_name or guest.name
        guest.email = target.email
        guest.phone = target.phone or guest.phone
    elif previous_role == "guest":
        guest = db.scalar(select(Guest).where(Guest.account_user_id == target.id))
        if guest:
            guest.account_user_id = None
    target.updated_at = utcnow_naive()
    log_user_activity(db, actor.id, target, "updated", "Account details or access updated.")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "The account email is already in use.") from exc
    db.refresh(target)
    return target


def delete_user(db: Session, actor: StaffUser, target: StaffUser) -> None:
    if target.deleted_at is not None:
        raise HTTPException(404, "User not found.")
    _ensure_manageable(actor, target, target.hotel_id or 0)
    retention_days = settings.user_min_retention_days
    now = utcnow_naive()
    if retention_days and target.created_at > now - timedelta(days=retention_days):
        raise HTTPException(409, f"User account cannot be deleted before the {retention_days}-day minimum retention period.")
    target.active = False
    target.deleted_at = now
    target.updated_at = now
    log_user_activity(db, actor.id, target, "deleted", "Account deactivated and archived; records retained.")
    db.commit()


def get_user_activity(db: Session, user: StaffUser) -> list[UserActivity]:
    return list(db.scalars(
        select(UserActivity)
        .where(UserActivity.target_user_id == user.id)
        .order_by(UserActivity.created_at.desc())
        .limit(100)
    ).all())
