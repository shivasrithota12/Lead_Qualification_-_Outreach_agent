"""
Pydantic schemas for EmailDraft endpoints.

Column reference (EmailDraft model):
    id, lead_id, owner_id, subject, body,
    approved, sent, edited, created_at, sent_at
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.lead import AuditLogResponse


# ── Embedded lead summary (returned inside draft detail) ──────────────────────

class LeadSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:         uuid.UUID
    name:       str
    company:    str | None
    job_title:  str | None
    industry:   str | None
    status:     str


# ── Core draft response ───────────────────────────────────────────────────────

class EmailDraftResponse(BaseModel):
    """Flat draft representation returned from list / edit / approve / reject."""
    model_config = ConfigDict(from_attributes=True)

    id:         uuid.UUID
    lead_id:    uuid.UUID
    owner_id:   uuid.UUID
    subject:    str | None
    body:       str | None
    approved:   bool
    sent:       bool
    edited:     bool
    created_at: datetime
    sent_at:    datetime | None


class EmailDraftDetailResponse(EmailDraftResponse):
    """Extended draft response for GET /{draft_id} — includes lead and audit log."""
    lead:       LeadSummary | None = None
    audit_logs: list[AuditLogResponse] = []


# ── List response ─────────────────────────────────────────────────────────────

class EmailDraftListResponse(BaseModel):
    total: int
    skip:  int
    limit: int
    items: list[EmailDraftResponse]


# ── Request bodies ────────────────────────────────────────────────────────────

class EmailDraftEditRequest(BaseModel):
    """Body for PUT /{draft_id}/edit."""
    subject: str = Field(..., min_length=1, max_length=500, description="Updated subject line")
    body:    str = Field(..., min_length=1, description="Updated email body")


# ── Approve / reject responses ────────────────────────────────────────────────

class ApproveResponse(EmailDraftResponse):
    """Returned after a successful approve+send."""
    message_id: str = Field(..., description="Provider message ID from the send operation")
    provider:   str = Field(..., description="Email provider used")
