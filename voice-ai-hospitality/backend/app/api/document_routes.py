from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import GuestDocument, StaffUser
from app.schemas import DocumentDecision, DocumentMetadataUpdate
from app.security import get_current_user, require_roles, scoped_hotel_id
from app.services.document_service import (
    DOCUMENT_TYPES,
    delete_document,
    document_to_dict,
    find_document,
    set_verification,
    upload_document,
)
from app.services.document_storage import DocumentStorage, encrypt_document_number

router = APIRouter(
    tags=["guest documents"],
    dependencies=[Depends(require_roles("super_admin", "hotel_admin", "receptionist", "document_reviewer"))],
)
storage = DocumentStorage()


@router.post("/api/guests/{guest_id}/documents", status_code=201)
def create_guest_document(
    guest_id: int,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[str, Form()],
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin", "receptionist")),
    hotel_id: int | None = Query(default=None),
    reservation_id: Annotated[int | None, Form()] = None,
    expiry_date: Annotated[date | None, Form()] = None,
    document_number: Annotated[str | None, Form(max_length=120)] = None,
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    document = upload_document(
        db, storage, guest_id, tenant_id, user, file, document_type,
        reservation_id, expiry_date, document_number,
    )
    return document_to_dict(document)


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
    tenant_id = scoped_hotel_id(user, hotel_id)
    query = select(GuestDocument).options(selectinload(GuestDocument.verification_history)).where(
        GuestDocument.guest_id == guest_id,
        GuestDocument.hotel_id == tenant_id,
        GuestDocument.deleted_at.is_(None),
    )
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


def _get_scoped_document(db: Session, document_id: int, user: StaffUser, hotel_id: int | None):
    return find_document(db, document_id, scoped_hotel_id(user, hotel_id))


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
        storage.read(document.storage_key),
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
        storage.read(document.storage_key),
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
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin", "receptionist")),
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


@router.patch("/api/documents/{document_id}/verify")
def verify_document(
    document_id: int,
    payload: DocumentDecision,
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin", "document_reviewer")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    return document_to_dict(set_verification(db, document, user, "verified", payload.notes))


@router.patch("/api/documents/{document_id}/reject")
def reject_document(
    document_id: int,
    payload: DocumentDecision,
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin", "document_reviewer")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    return document_to_dict(set_verification(db, document, user, "rejected", payload.notes))


@router.delete("/api/documents/{document_id}", status_code=204)
def remove_document(
    document_id: int,
    user: StaffUser = Depends(require_roles("super_admin", "hotel_admin")),
    hotel_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    document = _get_scoped_document(db, document_id, user, hotel_id)
    delete_document(db, storage, document)
