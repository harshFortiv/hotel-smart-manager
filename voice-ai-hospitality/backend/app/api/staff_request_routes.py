from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CallbackRequest, StaffUser
from app.schemas import CallbackStatusUpdate, ServiceRequestStatusUpdate
from app.security import require_roles, scoped_hotel_id
from app.services.customer_service import (
    callback_to_dict,
    find_service_request,
    list_callbacks,
    list_service_requests,
    request_to_dict,
    update_callback,
    update_service_request,
)
from app.services.document_storage import DocumentStorage, InvalidStorageKey, StorageObjectNotFound

router = APIRouter(prefix="/api", tags=["guest requests"])
storage = DocumentStorage()
staff_request_roles = require_roles("admin", "staff")


@router.get("/property-staff")
def property_staff(
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    rows = db.scalars(select(StaffUser).where(
        StaffUser.hotel_id == tenant_id,
        StaffUser.active.is_(True),
        StaffUser.deleted_at.is_(None),
        StaffUser.role.in_(("admin", "staff")),
    ).order_by(StaffUser.full_name, StaffUser.username)).all()
    return [{
        "id": row.id,
        "full_name": row.full_name or row.username,
        "role": row.role,
        "can_review_documents": row.can_review_documents,
    } for row in rows]


def _read_stored_file(key: str) -> bytes:
    try:
        return storage.read(key)
    except (InvalidStorageKey, StorageObjectNotFound) as exc:
        raise HTTPException(404, "Request attachment not found.") from exc


@router.get("/service-requests")
def property_requests(
    hotel_id: int | None = Query(default=None, gt=0),
    status: str | None = None,
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    if status and status not in {"submitted", "acknowledged", "in_progress", "waiting_for_guest", "resolved", "cancelled"}:
        raise HTTPException(422, "Unsupported request status.")
    rows = list_service_requests(db, tenant_id, status=status)
    return {"items": [request_to_dict(row) for row in rows]}


@router.get("/service-requests/{request_id}")
def property_request_detail(
    request_id: int,
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    return request_to_dict(find_service_request(db, request_id, tenant_id))


@router.patch("/service-requests/{request_id}")
def change_request_status(
    request_id: int,
    payload: ServiceRequestStatusUpdate,
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    request = find_service_request(db, request_id, tenant_id)
    return request_to_dict(update_service_request(
        db,
        request,
        user,
        payload.status,
        payload.notes,
        payload.assigned_staff_id,
        "assigned_staff_id" in payload.model_fields_set,
    ))


@router.get("/service-requests/{request_id}/attachment")
def download_request_attachment(
    request_id: int,
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    request = find_service_request(db, request_id, tenant_id)
    if not request.attachment_key:
        raise HTTPException(404, "Request attachment not found.")
    return Response(
        _read_stored_file(request.attachment_key),
        media_type=request.attachment_mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(request.attachment_name or 'attachment')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/callback-requests")
def property_callback_requests(
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    rows = list_callbacks(db, tenant_id)
    return {"items": [callback_to_dict(row) for row in rows]}


@router.patch("/callback-requests/{callback_id}")
def change_callback_status(
    callback_id: int,
    payload: CallbackStatusUpdate,
    hotel_id: int | None = Query(default=None, gt=0),
    user: StaffUser = Depends(staff_request_roles),
    db: Session = Depends(get_db),
):
    tenant_id = scoped_hotel_id(user, hotel_id)
    callback = db.scalar(select(CallbackRequest).where(
        CallbackRequest.id == callback_id,
        CallbackRequest.hotel_id == tenant_id,
    ))
    if callback is None:
        raise HTTPException(404, "Callback request not found.")
    return callback_to_dict(update_callback(db, callback, payload.status))
