import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OutreachStatus = Literal["draft", "sent", "opened", "replied"]
OutreachTone = Literal["professional", "friendly", "formal", "casual", "persuasive"]


# ---------------------------------------------------------------------------
# Base / shared
# ---------------------------------------------------------------------------

class OutreachBase(BaseModel):
    """Fields shared across outreach request/response schemas."""

    subject: str | None = Field(None, max_length=500, description="Email subject line")
    body: str | None = Field(None, description="Email body content")


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class OutreachCreate(OutreachBase):
    """Payload for manually creating an outreach message."""

    pass


class OutreachUpdate(BaseModel):
    """Update an existing outreach message — all fields optional."""

    subject: str | None = Field(None, max_length=500)
    body: str | None = None
    status: OutreachStatus | None = None
    sent_at: datetime | None = None


class OutreachGenerateRequest(BaseModel):
    """Request body to trigger AI-generated outreach for a specific lead."""

    lead_id: uuid.UUID = Field(..., description="UUID of the lead to generate outreach for")
    tone: OutreachTone = Field(
        "professional",
        description="Tone/style of the generated email",
    )


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class OutreachResponse(OutreachBase):
    """Full outreach message representation returned from the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    owner_id: uuid.UUID
    status: OutreachStatus = "draft"
    generated_at: datetime
    sent_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
