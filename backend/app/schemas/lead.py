"""
Pydantic schemas for Lead, EmailDraft, and AuditLog.

Column reference (from ORM models):
  Lead        : id, owner_id, name, email, phone, company, job_title,
                industry, company_size, buying_signals (JSON), score,
                classification, status, created_at
  EmailDraft  : id, lead_id, owner_id, subject, body, approved, sent,
                edited, created_at
  AuditLog    : id, lead_id, action, reason, timestamp
"""
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# ── Type aliases ──────────────────────────────────────────────────────────────

LeadStatus = Literal["new", "contacted", "qualified", "disqualified", "converted", "archived"]
LeadClassification = Literal["hot", "warm", "cold"]


# ═══════════════════════════════════════════════════════════════════════════════
# Lead schemas
# ═══════════════════════════════════════════════════════════════════════════════

class LeadCreate(BaseModel):
    """Payload for creating a new lead. name is required; all other fields optional."""

    name: str = Field(..., min_length=1, max_length=255, description="Lead's full name")
    email: EmailStr | None = Field(None, description="Lead's email address")
    phone: str | None = Field(None, max_length=50)
    company: str | None = Field(None, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    industry: str | None = Field(None, max_length=255)
    company_size: str | None = Field(
        None,
        max_length=50,
        description="e.g. '1-10', '11-50', '51-200', '201-500', '500+'",
    )
    buying_signals: dict[str, Any] | None = Field(
        None,
        description="Arbitrary key-value signals, e.g. {visited_pricing: true}",
    )


class LeadUpdate(BaseModel):
    """All fields optional — send only what needs to change."""

    name: str | None = Field(None, min_length=1, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=50)
    company: str | None = Field(None, max_length=255)
    job_title: str | None = Field(None, max_length=255)
    industry: str | None = Field(None, max_length=255)
    company_size: str | None = Field(None, max_length=50)
    buying_signals: dict[str, Any] | None = None
    status: LeadStatus | None = None
    classification: LeadClassification | None = None


class AuditLogResponse(BaseModel):
    """Read-only audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    action: str
    reason: str | None
    timestamp: datetime


class EmailDraftResponse(BaseModel):
    """Email draft attached to a lead."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lead_id: uuid.UUID
    owner_id: uuid.UUID
    subject: str | None
    body: str | None
    approved: bool
    sent: bool
    edited: bool
    created_at: datetime


class LeadResponse(BaseModel):
    """Single lead — returned from create / get-one / update."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    company: str | None
    job_title: str | None
    industry: str | None
    company_size: str | None
    buying_signals: dict[str, Any] | None
    score: float | None = Field(None, ge=0, le=100)
    classification: str | None
    status: str
    created_at: datetime


class LeadDetailResponse(LeadResponse):
    """
    Extended lead response for GET /api/leads/{lead_id}.
    Includes nested email drafts and audit log entries.
    """

    email_drafts: list[EmailDraftResponse] = []
    audit_logs: list[AuditLogResponse] = []


class LeadListResponse(BaseModel):
    """Paginated list of leads."""

    total: int
    skip: int
    limit: int
    items: list[LeadResponse]
