import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import StaffUser

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")
ROLES = {"super_admin", "hotel_admin", "receptionist", "document_reviewer", "guest"}
STAFF_ROLES = {"super_admin", "hotel_admin", "receptionist", "document_reviewer"}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 310_000).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_access_token(user: StaffUser) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user.id),
            "role": user.role,
            "hotel_id": user.hotel_id,
            "iat": now,
            "exp": now + timedelta(minutes=settings.jwt_expiration_minutes),
        },
        settings.secret_key,
        algorithm="HS256",
    )


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> StaffUser:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise unauthorized
    user = db.get(StaffUser, user_id)
    if not user or not user.active or user.role not in ROLES:
        raise unauthorized
    return user


def scoped_hotel_id(user: StaffUser, requested_hotel_id: int | None = None) -> int:
    if user.role == "super_admin":
        if requested_hotel_id is None:
            raise HTTPException(422, "hotel_id is required for Super Admin requests.")
        return requested_hotel_id
    if user.hotel_id is None:
        raise HTTPException(403, "This account is not assigned to a hotel.")
    if requested_hotel_id is not None and requested_hotel_id != user.hotel_id:
        raise HTTPException(404, "Resource not found.")
    return user.hotel_id


def require_roles(*roles: str):
    def dependency(user: StaffUser = Depends(get_current_user)) -> StaffUser:
        if user.role not in roles:
            raise HTTPException(403, "Your role is not allowed to perform this action.")
        return user
    return dependency


def require_staff(user: StaffUser = Depends(get_current_user)) -> StaffUser:
    if user.role not in STAFF_ROLES:
        raise HTTPException(403, "Staff access is required.")
    return user
