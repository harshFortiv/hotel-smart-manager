from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Hotel, StaffUser
from app.schemas import UserCreate, UserUpdate
from app.security import get_current_user, require_roles, scoped_hotel_id
from app.services.user_service import (
    create_user,
    delete_user,
    get_user_activity,
    list_users,
    update_user,
    user_to_dict,
)

router = APIRouter(
    prefix="/api",
    tags=["user management"],
    dependencies=[Depends(require_roles("super_admin", "hotel_admin"))],
)


def _hotel_scope(actor: StaffUser, requested_hotel_id: int | None) -> int | None:
    if actor.role == "super_admin":
        return requested_hotel_id
    return scoped_hotel_id(actor, requested_hotel_id)


def _require_hotel(db: Session, hotel_id: int) -> None:
    if db.get(Hotel, hotel_id) is None:
        raise HTTPException(404, "Property not found.")


@router.get("/users")
def users(
    hotel_id: int | None = Query(default=None, gt=0),
    role: str | None = Query(default=None),
    active: bool | None = None,
    search: str | None = Query(default=None, max_length=120),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    actor: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = _hotel_scope(actor, hotel_id)
    if hotel_id is not None:
        _require_hotel(db, hotel_id)
    if role and role not in {"hotel_admin", "receptionist", "document_reviewer", "guest"}:
        raise HTTPException(422, "Unsupported user role filter.")
    rows = list_users(db, hotel_id, role, active, search, offset, limit)
    return {"items": [user_to_dict(item) for item in rows], "offset": offset, "limit": limit}


@router.post("/users", status_code=201)
def create_account(
    payload: UserCreate,
    actor: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hotel_id = _hotel_scope(actor, payload.hotel_id)
    if hotel_id is None:
        raise HTTPException(422, "Select a property for this account.")
    _require_hotel(db, hotel_id)
    return user_to_dict(create_user(db, actor, payload.model_dump(), hotel_id))


@router.patch("/users/{user_id}")
def edit_account(
    user_id: int,
    payload: UserUpdate,
    actor: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.scalar(select(StaffUser).where(
        StaffUser.id == user_id,
        StaffUser.deleted_at.is_(None),
    ))
    if target is None:
        raise HTTPException(404, "User not found.")
    changes = payload.model_dump(exclude_unset=True)
    if "hotel_id" in changes and changes["hotel_id"] is not None:
        _require_hotel(db, changes["hotel_id"])
    return user_to_dict(update_user(db, actor, target, changes))


@router.delete("/users/{user_id}", status_code=204)
def remove_account(
    user_id: int,
    actor: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.scalar(select(StaffUser).where(
        StaffUser.id == user_id,
        StaffUser.deleted_at.is_(None),
    ))
    if target is None:
        raise HTTPException(404, "User not found.")
    delete_user(db, actor, target)


@router.get("/users/{user_id}/activity")
def user_activity(
    user_id: int,
    actor: StaffUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target = db.scalar(select(StaffUser).where(
        StaffUser.id == user_id,
        StaffUser.deleted_at.is_(None),
    ))
    if target is None:
        raise HTTPException(404, "User not found.")
    hotel_id = target.hotel_id or 0
    if target.role == "super_admin":
        raise HTTPException(403, "Super Admin activity is restricted.")
    if actor.role == "hotel_admin":
        if hotel_id != actor.hotel_id or target.role == "hotel_admin":
            raise HTTPException(404, "User not found.")
        if actor.id == target.id:
            raise HTTPException(403, "You cannot view your own administrative audit record here.")
    rows = get_user_activity(db, target)
    return [{
        "action": row.action,
        "details": row.details,
        "created_at": row.created_at.isoformat(),
        "actor_id": row.actor_id,
    } for row in rows]
