"""
listing.py — Pydantic models for request/response validation and MongoDB documents.
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class ListingCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, description="Unique listing name")
    price: Optional[str] = Field(None, max_length=100)
    size: Optional[str] = Field(None, max_length=100)
    status: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = Field(None, max_length=1000)
    # listing_id is NOT accepted from clients — it is auto-generated server-side


class ListingUpdate(BaseModel):
    price: Optional[str] = Field(None, max_length=100)
    size: Optional[str] = Field(None, max_length=100)
    status: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = Field(None, max_length=1000)


class ListingResponse(BaseModel):
    id: str = Field(alias="_id")
    listing_id: Optional[str] = None   # Short human-friendly ID, e.g. "L001"
    name: str
    price: Optional[str] = None
    size: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        populate_by_name = True


# ─── LLM Parsed Output ───────────────────────────────────────────────────────

class LLMData(BaseModel):
    """
    The `data` sub-object returned by the LLM.
    listing_id is populated when the user says an explicit ID like "Update L101".
    """
    listing_id: Optional[str] = None   # e.g. "L101" — extracted from speech
    name: Optional[str] = None
    price: Optional[str] = None
    size: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None


class LLMResponse(BaseModel):
    """
    Strict schema expected from the Groq LLM.
    Any extra fields are ignored; missing required fields raise ValidationError.
    """
    operation: str          # CREATE | UPDATE | DELETE | READ | CONFIRMATION | UNKNOWN
    confidence: float       # 0.0 – 1.0
    data: LLMData
    confirmation_intent: str  # YES | NO | NULL
    reasoning: str

    def is_high_confidence(self, threshold: float) -> bool:
        return self.confidence >= threshold

    def is_confirmation_op(self) -> bool:
        return self.operation.upper() == "CONFIRMATION"


# ─── Session State ────────────────────────────────────────────────────────────

class PendingOperation(BaseModel):
    """Stored in session when a CREATE conflicts with an existing listing."""
    type: str                           # Always "CREATE" currently; extensible
    data: LLMData
    original_name: str                  # The name that caused the conflict
    original_id: Optional[str] = None   # listing_id of the existing doc (preferred for update)


class SessionState(BaseModel):
    """
    Per-WebSocket session state.
    Production upgrade: serialize to Redis for sticky-session-free scaling.
    """
    pending_operation: Optional[PendingOperation] = None
    awaiting_confirmation: bool = False
    session_id: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_activity: datetime = Field(default_factory=datetime.utcnow)

    def clear(self) -> None:
        self.pending_operation = None
        self.awaiting_confirmation = False
        self.last_activity = datetime.utcnow()

    def set_pending(self, op: PendingOperation) -> None:
        self.pending_operation = op
        self.awaiting_confirmation = True
        self.last_activity = datetime.utcnow()
