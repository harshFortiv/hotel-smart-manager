from datetime import datetime, date, timezone
from sqlalchemy import String, Integer, Date, DateTime, ForeignKey, Text, Float, Boolean, BigInteger, CheckConstraint, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Hotel(Base):
    __tablename__ = "hotels"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    timezone: Mapped[str] = mapped_column(String(80), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(String(180), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(180), nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    images: Mapped[list | None] = mapped_column(JSON, nullable=True)
    amenities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    room_categories: Mapped[list | None] = mapped_column(JSON, nullable=True)
    check_in_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    check_out_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    restaurant_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    restaurant_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    facilities: Mapped[list | None] = mapped_column(JSON, nullable=True)
    services: Mapped[list | None] = mapped_column(JSON, nullable=True)
    rooms = relationship("Room", back_populates="hotel")
    guests = relationship("Guest", back_populates="hotel")
    service_requests = relationship("ServiceRequest", back_populates="hotel")


class HotelVoiceAgent(Base):
    __tablename__ = "hotel_voice_agents"
    __table_args__ = (
        CheckConstraint("execution_mode IN ('pipeline', 'realtime')", name="ck_hotel_voice_agents_execution_mode"),
    )
    hotel_id: Mapped[int] = mapped_column(
        ForeignKey("hotels.id", ondelete="CASCADE"),
        primary_key=True,
    )
    fish_agent_id: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    execution_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="pipeline")
    inbound_phone_number: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    fish_phone_number_id: Mapped[str | None] = mapped_column(String(120), nullable=True, unique=True)
    fish_phone_number: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    asr_model: Mapped[str] = mapped_column(String(80), nullable=False, default="transcribe-2-pro")
    tts_model: Mapped[str] = mapped_column(String(80), nullable=False, default="s3-pro")
    voice_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    hotel = relationship("Hotel")


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    room_number: Mapped[str] = mapped_column(String(30), unique=True)
    room_type: Mapped[str] = mapped_column(String(80), default="standard")
    price_per_night: Mapped[float] = mapped_column(Float, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=2)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    hotel = relationship("Hotel", back_populates="rooms")

class Guest(Base):
    __tablename__ = "guests"
    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(40), index=True)
    email: Mapped[str | None] = mapped_column(String(180), nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(30), default="en")
    account_user_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id", ondelete="SET NULL"), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)
    hotel = relationship("Hotel", back_populates="guests")
    reservations = relationship("Reservation", back_populates="guest")
    documents = relationship("GuestDocument", back_populates="guest")
    account_user = relationship("StaffUser", back_populates="guest_profile")

class Reservation(Base):
    __tablename__ = "reservations"
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    guest_id: Mapped[int] = mapped_column(ForeignKey("guests.id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"))
    check_in: Mapped[date] = mapped_column(Date)
    check_out: Mapped[date] = mapped_column(Date)
    guests_count: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30), default="confirmed")
    total_amount: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)
    guest = relationship("Guest", back_populates="reservations")
    room = relationship("Room")

class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (Index("ix_calls_provider_call_id", "provider_call_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    guest_id: Mapped[int | None] = mapped_column(ForeignKey("guests.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True, index=True)
    provider_call_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fish_agent_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    language: Mapped[str] = mapped_column(String(30), default="unknown")
    intent: Mapped[str] = mapped_column(String(80), default="unknown")
    status: Mapped[str] = mapped_column(String(30), default="completed")
    handled_by: Mapped[str] = mapped_column(String(20), default="ai", nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)
    transcripts = relationship("Transcript", back_populates="call", cascade="all, delete-orphan")

class Transcript(Base):
    __tablename__ = "transcripts"
    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id"), index=True)
    speaker: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)
    call = relationship("Call", back_populates="transcripts")

class Escalation(Base):
    __tablename__ = "escalations"
    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), nullable=True)
    guest_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reason: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    status: Mapped[str] = mapped_column(String(30), default="open")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)

class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    content: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80), default="faq")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)


class StaffUser(Base):
    __tablename__ = "staff_users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'staff', 'guest')",
            name="ck_staff_users_role",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    email: Mapped[str | None] = mapped_column(String(180), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    hotel_id: Mapped[int | None] = mapped_column(ForeignKey("hotels.id"), nullable=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    can_review_documents: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    guest_profile = relationship("Guest", back_populates="account_user", uselist=False)


class ServiceRequest(Base):
    __tablename__ = "service_requests"
    __table_args__ = (
        CheckConstraint(
            "category IN ('housekeeping', 'maintenance', 'room_service', 'food_beverages', "
            "'laundry', 'transportation', 'general_enquiry', 'complaint', 'other')",
            name="ck_service_requests_category",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="ck_service_requests_priority",
        ),
        CheckConstraint(
            "status IN ('submitted', 'acknowledged', 'in_progress', 'waiting_for_guest', 'resolved', 'cancelled')",
            name="ck_service_requests_status",
        ),
        Index("ix_service_requests_hotel_status", "hotel_id", "status"),
        Index("ix_service_requests_user_created", "user_id", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    request_number: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    room_number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="submitted")
    assigned_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    attachment_key: Mapped[str | None] = mapped_column(String(180), nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_mime_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    preferred_service_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user = relationship("StaffUser", foreign_keys=[user_id])
    assigned_staff = relationship("StaffUser", foreign_keys=[assigned_staff_id])
    hotel = relationship("Hotel", back_populates="service_requests")
    history = relationship("RequestHistory", back_populates="request", cascade="all, delete-orphan", order_by="RequestHistory.created_at")


class RequestHistory(Base):
    __tablename__ = "request_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    request = relationship("ServiceRequest", back_populates="history")
    actor = relationship("StaffUser")


class CallbackRequest(Base):
    __tablename__ = "callback_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'acknowledged', 'completed', 'cancelled')", name="ck_callback_requests_status"),
        Index("ix_callback_requests_hotel_status", "hotel_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False, index=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(40), nullable=False)
    preferred_time: Mapped[str] = mapped_column(String(180), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    user = relationship("StaffUser")
    hotel = relationship("Hotel")


class UserActivity(Base):
    __tablename__ = "user_activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    target_user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False, index=True)
    hotel_id: Mapped[int | None] = mapped_column(ForeignKey("hotels.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    details: Mapped[str | None] = mapped_column(String(240), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    actor = relationship("StaffUser", foreign_keys=[actor_id])
    target_user = relationship("StaffUser", foreign_keys=[target_user_id])


class GuestDocument(Base):
    __tablename__ = "guest_documents"
    __table_args__ = (
        CheckConstraint("file_size > 0", name="ck_guest_document_positive_size"),
        CheckConstraint(
            "document_type IN ('aadhaar_card', 'passport', 'driving_licence', 'pan_card', "
            "'visa', 'booking_confirmation', 'payment_receipt', 'other')",
            name="ck_guest_documents_document_type",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="ck_guest_documents_verification_status",
        ),
        Index("ix_guest_documents_hotel_guest", "hotel_id", "guest_id"),
        Index("ix_guest_documents_status_type", "verification_status", "document_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id", ondelete="CASCADE"), nullable=False)
    guest_id: Mapped[int] = mapped_column(ForeignKey("guests.id", ondelete="CASCADE"), nullable=False)
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservations.id", ondelete="SET NULL"), nullable=True)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    document_number_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    assigned_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True, index=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, onupdate=utcnow_naive, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    guest = relationship("Guest", back_populates="documents")
    reservation = relationship("Reservation")
    verification_history = relationship("DocumentVerificationHistory", back_populates="document", cascade="all, delete-orphan")
    assignment_history = relationship(
        "DocumentReviewAssignmentHistory",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentReviewAssignmentHistory.created_at",
    )


class DocumentVerificationHistory(Base):
    __tablename__ = "document_verification_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("guest_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    document = relationship("GuestDocument", back_populates="verification_history")


class DocumentReviewAssignmentHistory(Base):
    __tablename__ = "document_review_assignment_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("guest_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    new_reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"), nullable=True)
    assigned_by: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
    document = relationship("GuestDocument", back_populates="assignment_history")
