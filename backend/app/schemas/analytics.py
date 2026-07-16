"""
Pydantic schemas for the analytics endpoints.

These match the AnalyticsSummary interface expected by the frontend
(frontend/src/types/index.ts).
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class AnalyticsSummaryResponse(BaseModel):
    """
    Pipeline analytics summary for the authenticated user.

    Counts are scoped to leads and drafts owned by the requesting user.
    """

    # ── Lead counts ───────────────────────────────────────────────────────────
    total_leads: int = Field(..., description="Total leads owned by user")
    qualified_leads: int = Field(..., description="Leads with status='qualified'")
    disqualified_leads: int = Field(
        ..., description="Leads with status='archived' or classification='disqualify'"
    )
    new_leads: int = Field(..., description="Leads with status='new'")
    contacted_leads: int = Field(..., description="Leads with status='contacted'")
    nurture_leads: int = Field(..., description="Leads with status='nurture'")

    # ── Outreach / draft counts ───────────────────────────────────────────────
    total_outreach: int = Field(..., description="Total email drafts for this user")
    sent_outreach: int = Field(..., description="Drafts that have been sent")
    draft_outreach: int = Field(
        ..., description="Drafts that are pending (not sent, not approved)"
    )
    replied_outreach: int = Field(
        0, description="Drafts with replies (not yet tracked; always 0)"
    )

    # ── Rates ─────────────────────────────────────────────────────────────────
    qualification_rate: float = Field(
        ..., description="qualified_leads / total_leads * 100 (0 if no leads)"
    )
    reply_rate: float = Field(
        0.0, description="Reply rate (not yet tracked; always 0.0)"
    )
    avg_score: float = Field(
        ..., description="Average AI score of scored leads (0 if none)"
    )


class PipelineStatusResponse(BaseModel):
    """Lead counts grouped by status."""

    pipeline: dict[str, int] = Field(
        ...,
        description="Map of status label → count for the authenticated user's leads",
    )
