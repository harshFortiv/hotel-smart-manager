from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Guest, GuestDocument, StaffUser
from app.schemas import DocumentDecision, DocumentMetadataUpdate, DocumentReviewerAssignment
from app.security import STAFF_ROLES, get_current_user, require_roles, scoped_hotel_id
from app.services.document_service import (
    DOCUMENT_TYPES,
    assign_document_reviewer,
    delete_document,
    document_to_dict,
    find_document,
    set_verification,
    upload_document,
)
from app.services.document_storage import (
    DocumentStorage,
    InvalidStorageKey,
    StorageObjectNotFound,
    encrypt_document_number,
)

router = APIRouter(
    tags=["guest documents"],
)
storage = DocumentStorage()


def _read_stored_file(key: str) -> bytes:
    try:
        return storage.read(key)
    except (InvalidStorageKey, StorageObjectNotFound) as exc:
        raise HTTPException(404, "Stored document not found.") from exc


def _guest_profile(db: Session, user: StaffUser) -> Guest:
    guest = db.scalar(select(Guest).where(
        Guest.account_user_id == user.id,
        Guest.hotel_id == user.hotel_id,
    ))
    if guest is None:
        raise HTTPException(404, "Guest profile not found.")
    return guest


def _document_scope(db: Session, user: StaffUser, requested_hotel_id: int | None) -> tuple[int, int | None]:
    if user.role == "guest":
        if requested_hotel_id is not None and requested_hotel_id != user.hotel_id:
            raise HTTPException(404, "Resource not found.")
        guest = _guest_profile(db, user)
        return guest.hotel_id, guest.id
    if user.role not in STAFF_ROLES:
        raise HTTPException(403, "Staff access is required.")
    return scoped_hotel_id(user, requested_hotel_id), None


def _list_guest_documents(
    db: Session,
    user: StaffUser,
    guest_id: int,
    hotel_id: int,
    category: str | None,
    verification_status: str | None,
    search: str | None,
    offset: int,
    limit: int,
):
    query = select(GuestDocument).options(
        selectinload(GuestDocument.verification_history),
        selectinload(GuestDocument.assignment_history),
    ).where(
        GuestDocument.guest_id == guest_id,
        GuestDocument.hotel_id == hotel_id,
        GuestDocument.deleted_at.is_(None),
    )
    if user.role == "staff":
        access = GuestDocument.uploaded_by == user.id
        if user.can_review_documents:
            access = or_(access, GuestDocument.assigned_reviewer_id == user.id)
        query = query.where(access)
    if category:
        if category not in DOCUMENT_TYPES:
            raise HTTPException(422, "Unsupported document category.")
        query = query.where(GuestDocument.document_type == category)
    if verification_status:
        if verification_status not in {"pending", "verified", "rejected"}:
            raise HTTPException(422, "Unsupported verification status.")
        query = query.where(GuestDocument.verification_status == verification_status)
    if search:
        query = query.where(GuestDocument.original_filename.ilike(f"%{search}%"))
    rows = db.scalars(query.order_by(GuestDocument.uploaded_at.desc()).offset(offset).limit(limit)).all()
    return {"items": [document_to_dict(row) for row in rows], "offset": offset, "limit": limit}


def _create_document(
    db: Session,
    user: StaffUser,
    guest_id: int,
    hotel_id: int,
    file: UploadFile,
    document_type: str,
    reservation_id: int | None,
    expiry_date: date | None,
    document_number: str | None,
):
    document = upload_document(
        db, storage, guest_id, hotel_id, user, file, document_type,
        reservation_id, expiry_date, document_number,
    )
    return document_to_dict(document)


@router.post("/api/guests/{guest_id}/documents", status_code=201)
def create_guest_document(
    guest_id: int,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[str, Form()],
    user: StaffUser = Depends(get_current_user),
    hotel_id: int | None = Query(default=None),
    reservation_id: Annotated[int | None, Form()] = None,
    expiry_date: Annotated[date | None, Form()] = None,
    document_number: Annotated[str | None, Form(max_length=120)] = None,
    db: Session = Depends(get_db),
):
    tenant_id, own_guest_id = _document_scope(db, user, hotel_id)
    if own_guest_id is not None and own_guest_id != guest_id:
        raise HTTPException(404, "Guest not found.")
    return _create_document(
        db, user, guest_id, tenant_id, file, document_type,
        reservation_id, expiry_date, document_number,
    )


@router.post("/api/customer/documents", status_code=201)
def create_customer_document(
    file: Annotated[UploadFile, File()],
    document_type: Annotated[str, Form()],
    user: StaffUser = Depends(require_roles("guest")),
    reservation_id: Annotated[int | None, Form()] = None,
    expiry_date: Annotated[date | None, Form()] = None,
    document_number: Annotated[str | None, Form(max_length=120)] = None,
    db: Session = Depends(get_db),
):
    guest = _guest_profile(db, user)
    return _create_document(
        db, user, guest.id, guest.hotel_id, file, document_type,
        reservation_id, expiry_date, document_number,
    )


@router.get("/api/guests/{guest_id}/documents")
def list_guest_documents(
    guest_id: int,
    user: StaffUser = Depends(get_current_user),
    hotel_id: int | None = Query(default=None),
    category: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    tenant_id, own_guest_id = _document_scope(db, user, hotel_id)
    if own_guest_id is not None and own_guest_id != guest_id:
        raise HTTPException(404, "Guest not found.")
    return _list_guest_documents(
        db, user, guest_id, tenant_id, category, verification_status, search, offset, limit,
    )


@router.get("/api/customer/documents")
def list_customer_documents(
    category: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    user: StaffUser = Depends(require_roles("guest")),
    db: Session = Depends(get_db),
):
    guest = _guest_profile(db, user)
    return _list_guest_documents(
        db, user, guest.id, guest.hotel_id, category, verification_status, search, offset, limit,
    )


def _get_scoped_document(db: Session, document_id: int, user: StaffUser, hotel_id: int | None):
    tenant_id, guest_id = _document_scope(db, user, hotel_id)
    document = find_document(db, document_id, tenant_id, guest_id)
    if user.role == "staff" and document.uploaded_by != user.id:
        if not user.can_review_documents or document.assigned_reviewer_id != user.id:
            raise HTTPException(404, "Document not found.")
    return document


def _require_document_review_permission(user: StaffUser = Depends(get_current_user)) -> StaffUser:
    if user.role == "admin":
        return user
    if user.role == "staff" and user.can_review_documents:
        return user
    raise HTTPException(403, "Document review permission is required.")


@router.get("/api/documents/{document_id}")
def get_document(
    document_id: int,
    user: StaffUser = Depends(get_current_user),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return document_to_dict(_get_scoped_document(db, document_id, user, hotel_id))


@router.get("/api/documents/{document_id}/preview")
def preview_document(
    document_id: int,
    user: StaffUser = Depends(get_current_user),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    return Response(
        _read_stored_file(document.storage_key),
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.original_filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/documents/{document_id}/download")
def download_document(
    document_id: int,
    user: StaffUser = Depends(get_current_user),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    return Response(
        _read_stored_file(document.storage_key),
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.original_filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/api/documents/{document_id}")
def update_document(
    document_id: int,
    payload: DocumentMetadataUpdate,
    user: StaffUser = Depends(require_roles("admin", "staff")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    changes = payload.model_dump(exclude_unset=True)
    if "document_type" in changes and changes["document_type"] is None:
        raise HTTPException(422, "document_type cannot be null.")
    if "document_number" in changes:
        document.document_number_encrypted = encrypt_document_number(changes.pop("document_number"))
    for name, value in changes.items():
        setattr(document, name, value)
    db.commit()
    db.refresh(document)
    return document_to_dict(document)


@router.patch("/api/documents/{document_id}/assign")
def assign_reviewer(
    document_id: int,
    payload: DocumentReviewerAssignment,
    user: StaffUser = Depends(require_roles("admin")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    return document_to_dict(assign_document_reviewer(db, document, user, payload.reviewer_id))


@router.patch("/api/documents/{document_id}/verify")
def verify_document(
    document_id: int,
    payload: DocumentDecision,
    user: StaffUser = Depends(_require_document_review_permission),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    if user.role == "staff" and document.assigned_reviewer_id != user.id:
        raise HTTPException(403, "This document is not assigned to you for review.")
    return document_to_dict(set_verification(db, document, user, "verified", payload.notes))


@router.patch("/api/documents/{document_id}/reject")
def reject_document(
    document_id: int,
    payload: DocumentDecision,
    user: StaffUser = Depends(_require_document_review_permission),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    if user.role == "staff" and document.assigned_reviewer_id != user.id:
        raise HTTPException(403, "This document is not assigned to you for review.")
    if not payload.notes or not payload.notes.strip():
        raise HTTPException(422, "A rejection reason is required.")
    return document_to_dict(set_verification(db, document, user, "rejected", payload.notes))


@router.delete("/api/documents/{document_id}", status_code=204)
def remove_document(
    document_id: int,
    user: StaffUser = Depends(require_roles("admin")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    delete_document(db, storage, document)
