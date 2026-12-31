from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class GuestCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str = Field(min_length=5, max_length=40)
    email: str | None = None
    preferred_language: str = "en"
    hotel_id: int | None = None

class GuestOut(GuestCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)

class ReservationCreate(BaseModel):
    guest_id: int
    room_type: str = "standard"
    check_in: date
    check_out: date
    guests_count: int = Field(default=1, ge=1, le=12)
    hotel_id: int | None = None

class KnowledgeCreate(BaseModel):
    title: str
    content: str
    category: str = "faq"
    hotel_id: int | None = None

class EscalationCreate(BaseModel):
    reason: str
    guest_name: str | None = None
    phone: str | None = None
    notes: str | None = None
    priority: str = "normal"
    hotel_id: int | None = None


DocumentType = Literal[
    "aadhaar_card", "passport", "driving_licence", "pan_card", "visa",
    "booking_confirmation", "payment_receipt", "other",
]


class DocumentMetadataUpdate(BaseModel):
    document_type: DocumentType | None = None
    expiry_date: date | None = None
    document_number: str | None = Field(default=None, max_length=120)


class DocumentDecision(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)

class DocumentReviewerAssignment(BaseModel):
    reviewer_id: int | None = Field(default=None, gt=0)


class HotelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    timezone: str = Field(min_length=1, max_length=80)

class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=180)
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(min_length=5, max_length=40)
    password: str = Field(min_length=12, max_length=128)
    role: Literal["admin", "staff", "guest"]
    is_active: bool = True
    can_review_documents: bool = False

class GuestRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=180)
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str = Field(min_length=5, max_length=40)
    password: str = Field(min_length=12, max_length=128)

class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=180)
    email: str | None = Field(default=None, min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, min_length=5, max_length=40)
    password: str | None = Field(default=None, min_length=12, max_length=128)
    role: Literal["admin", "staff", "guest"] | None = None
    is_active: bool | None = None
    can_review_documents: bool | None = None

class HotelProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    timezone: str | None = Field(default=None, min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=2000)
    location: str | None = Field(default=None, max_length=180)
    description: str | None = Field(default=None, max_length=5000)
    contact_phone: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    image_url: str | None = Field(default=None, max_length=2000)
    images: list[str] | None = None
    amenities: list[str] | None = None
    room_categories: list[str] | None = None
    check_in_time: str | None = Field(default=None, max_length=20)
    check_out_time: str | None = Field(default=None, max_length=20)
    restaurant_name: str | None = Field(default=None, max_length=180)
    restaurant_info: str | None = Field(default=None, max_length=2000)
    facilities: list[str] | None = None
    services: list[str] | None = None


class HotelVoiceAgentUpdate(BaseModel):
    fish_agent_id: str = Field(min_length=1, max_length=120)
    execution_mode: Literal["pipeline", "realtime"] = "pipeline"
    inbound_phone_number: str | None = Field(default=None, min_length=8, max_length=40, pattern=r"^\+[1-9]\d{7,14}$")
    fish_phone_number_id: str | None = Field(default=None, min_length=1, max_length=120)
    asr_model: str = Field(default="transcribe-2-pro", min_length=1, max_length=80)
    tts_model: str = Field(default="s3-pro", min_length=1, max_length=80)
    voice_id: str | None = Field(default=None, max_length=120)


class ServiceRequestCreate(BaseModel):
    category: Literal[
        "housekeeping", "maintenance", "room_service", "food_beverages", "laundry",
        "transportation", "general_enquiry", "complaint", "other",
    ]
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=1, max_length=5000)
    room_number: str | None = Field(default=None, max_length=30)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    preferred_service_time: datetime | None = None

class ServiceRequestStatusUpdate(BaseModel):
    status: Literal["acknowledged", "in_progress", "waiting_for_guest", "resolved", "cancelled"]
    notes: str | None = Field(default=None, max_length=2000)
    assigned_staff_id: int | None = Field(default=None, gt=0)

class CallbackRequestCreate(BaseModel):
    phone_number: str = Field(min_length=5, max_length=40)
    preferred_time: str = Field(min_length=2, max_length=180)
    reason: str = Field(min_length=1, max_length=2000)

class CallbackStatusUpdate(BaseModel):
    status: Literal["acknowledged", "completed", "cancelled"]

class CustomerProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=180)
    phone: str | None = Field(default=None, min_length=5, max_length=40)

class VoiceText(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


class EscalationUpdate(BaseModel):
    status: Literal["open", "in_progress", "resolved"]
