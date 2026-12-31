from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StaffUser, UserActivity
from app.schemas import GuestRegistration
from app.security import create_access_token, get_current_user, verify_password
from app.services.user_service import register_guest

router = APIRouter(prefix="/api/auth", tags=["authentication"])


@router.post("/register", status_code=201)
def register(payload: GuestRegistration, db: Session = Depends(get_db)):
    user = register_guest(db, payload.model_dump())
    return {"id": user.id, "full_name": user.full_name, "email": user.email}


@router.post("/token")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    login_name = form_data.username.strip()
    user = db.scalar(select(StaffUser).where(
        or_(StaffUser.username == login_name, StaffUser.email == login_name.lower())
    ))
    if not user or not user.active or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password.", headers={"WWW-Authenticate": "Bearer"})
    db.add(UserActivity(
        actor_id=user.id,
        target_user_id=user.id,
        hotel_id=user.hotel_id,
        action="login",
        details="Successful sign-in.",
    ))
    db.commit()
    return {"access_token": create_access_token(user), "token_type": "bearer"}


@router.get("/me")
def current_user(user: StaffUser = Depends(get_current_user)):
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name or user.username,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "can_review_documents": user.can_review_documents,
        "hotel_id": user.hotel_id,
    }
