from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import (
    DocumentReviewAssignmentHistory,
    DocumentVerificationHistory,
    Guest,
    GuestDocument,
    Reservation,
    StaffUser,
    utcnow_naive,
)
from app.services.document_storage import DocumentStorage, encrypt_document_number

DOCUMENT_FORMATS = {
    ".pdf": ("application/pdf", lambda b: b.startswith(b"%PDF-")),
    ".jpg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".png": ("image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    ".webp": ("image/webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
}
DOCUMENT_TYPES = {
    "aadhaar_card", "passport", "driving_licence", "pan_card", "visa",
    "booking_confirmation", "payment_receipt", "other",
}


def validate_document(content: bytes, filename: str, declared_mime: str | None) -> tuple[str, str]:
    suffix = Path(filename).suffix.lower()
    signature = DOCUMENT_FORMATS.get(suffix)
    if not signature or not content or not signature[1](content):
        raise HTTPException(415, "Unsupported or invalid document file content.")
    expected_mime = signature[0]
    if declared_mime != expected_mime:
        raise HTTPException(415, "The file MIME type does not match its content.")
    return suffix, expected_mime


def document_to_dict(document: GuestDocument) -> dict:
    return {
        "id": document.id,
        "hotel_id": document.hotel_id,
        "guest_id": document.guest_id,
        "reservation_id": document.reservation_id,
        "document_type": document.document_type,
        "original_filename": document.original_filename,
        "mime_type": document.mime_type,
        "file_size": document.file_size,
        "expiry_date": document.expiry_date.isoformat() if document.expiry_date else None,
        "verification_status": document.verification_status,
        "verification_notes": document.verification_notes,
        "uploaded_by": document.uploaded_by,
        "verified_by": document.verified_by,
        "assigned_reviewer_id": document.assigned_reviewer_id,
        "uploaded_at": document.uploaded_at.isoformat(),
        "verified_at": document.verified_at.isoformat() if document.verified_at else None,
        "updated_at": document.updated_at.isoformat(),
        "verification_history": [
            {
                "previous_status": event.previous_status,
                "new_status": event.new_status,
                "notes": event.notes,
                "actor_id": event.actor_id,
                "created_at": event.created_at.isoformat(),
            }
            for event in sorted(document.verification_history, key=lambda row: row.created_at)
        ],
        "assignment_history": [
            {
                "previous_reviewer_id": event.previous_reviewer_id,
                "new_reviewer_id": event.new_reviewer_id,
                "assigned_by": event.assigned_by,
                "created_at": event.created_at.isoformat(),
            }
            for event in document.assignment_history
        ],
    }


def upload_document(
    db: Session,
    storage: DocumentStorage,
    guest_id: int,
    hotel_id: int,
    actor: StaffUser,
    file: UploadFile,
    document_type: str,
    reservation_id: int | None,
    expiry_date,
    document_number: str | None,
) -> GuestDocument:
    guest = db.scalar(select(Guest).where(Guest.id == guest_id, Guest.hotel_id == hotel_id))
    if guest is None:
        raise HTTPException(404, "Guest not found.")
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(422, "Unsupported document category.")
    content = file.file.read(settings.max_document_size_bytes + 1)
    if len(content) > settings.max_document_size_bytes:
        raise HTTPException(413, "Document exceeds the configured file-size limit.")
    suffix, mime_type = validate_document(content, file.filename or "", file.content_type)
    if reservation_id is not None:
        reservation = db.scalar(
            select(Reservation).where(
                Reservation.id == reservation_id,
                Reservation.guest_id == guest_id,
                Reservation.hotel_id == hotel_id,
            )
        )
        if reservation is None:
            raise HTTPException(404, "Reservation not found for this guest.")
    safe_filename = (file.filename or "document").replace("\\", "/").split("/")[-1][:255]
    storage_key = storage.save(content, suffix)
    document = GuestDocument(
        hotel_id=hotel_id,
        guest_id=guest_id,
        reservation_id=reservation_id,
        document_type=document_type,
        original_filename=safe_filename,
        storage_key=storage_key,
        mime_type=mime_type,
        file_size=len(content),
        document_number_encrypted=encrypt_document_number(document_number),
        expiry_date=expiry_date,
        uploaded_by=actor.id,
    )
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        storage.delete(storage_key)
        raise
    return document


def find_document(
    db: Session,
    document_id: int,
    hotel_id: int,
    guest_id: int | None = None,
) -> GuestDocument:
    query = select(GuestDocument).options(
        selectinload(GuestDocument.verification_history),
        selectinload(GuestDocument.assignment_history),
    ).where(
            GuestDocument.id == document_id,
            GuestDocument.hotel_id == hotel_id,
            GuestDocument.deleted_at.is_(None),
        )
    if guest_id is not None:
        query = query.where(GuestDocument.guest_id == guest_id)
    document = db.scalar(query)
    if document is None:
        raise HTTPException(404, "Document not found.")
    return document


def assign_document_reviewer(
    db: Session,
    document: GuestDocument,
    actor: StaffUser,
    reviewer_id: int | None,
) -> GuestDocument:
    if reviewer_id is not None:
        reviewer = db.scalar(select(StaffUser).where(
            StaffUser.id == reviewer_id,
            StaffUser.hotel_id == document.hotel_id,
            StaffUser.role == "staff",
            StaffUser.can_review_documents.is_(True),
            StaffUser.active.is_(True),
            StaffUser.deleted_at.is_(None),
        ))
        if reviewer is None:
            raise HTTPException(422, "Choose an active Staff user with document review permission.")

    previous_reviewer_id = document.assigned_reviewer_id
    if previous_reviewer_id == reviewer_id:
        return document
    document.assigned_reviewer_id = reviewer_id
    document.updated_at = utcnow_naive()
    db.add(DocumentReviewAssignmentHistory(
        document_id=document.id,
        previous_reviewer_id=previous_reviewer_id,
        new_reviewer_id=reviewer_id,
        assigned_by=actor.id,
        created_at=document.updated_at,
    ))
    db.commit()
    db.refresh(document)
    return document


def set_verification(
    db: Session, document: GuestDocument, actor: StaffUser, status: str, notes: str | None
) -> GuestDocument:
    previous = document.verification_status
    document.verification_status = status
    document.verification_notes = notes
    document.verified_by = actor.id
    now = utcnow_naive()
    document.verified_at = now
    document.updated_at = now
    db.add(DocumentVerificationHistory(
        document_id=document.id,
        actor_id=actor.id,
        previous_status=previous,
        new_status=status,
        notes=notes,
    ))
    db.commit()
    db.refresh(document)
    return document


def delete_document(db: Session, storage: DocumentStorage, document: GuestDocument) -> None:
    min_days = settings.document_min_retention_days
    now = utcnow_naive()
    if min_days and document.uploaded_at > now - timedelta(days=min_days):
        raise HTTPException(409, f"Document cannot be deleted before the {min_days}-day minimum retention period.")
    storage.delete(document.storage_key)
    document.deleted_at = now
    document.updated_at = now
    db.commit()
