"""
Analytics API
─────────────
Endpoints:
  GET /api/analytics/summary  – Pipeline KPIs for the authenticated user
  GET /api/analytics/pipeline – Lead counts grouped by lifecycle status

All endpoints require Bearer authentication.  All queries are scoped to the
authenticated user's own leads and email drafts.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.models.user import User
from app.schemas.analytics import AnalyticsSummaryResponse, PipelineStatusResponse

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/summary
# ═══════════════════════════════════════════════════════════════════════════════

@router.get(
    "/summary",
    response_model=AnalyticsSummaryResponse,
    summary="Pipeline analytics summary",
    description=(
        "Returns aggregated KPIs for the authenticated user's pipeline: "
        "lead counts by status, email draft counts, qualification rate, and "
        "average AI score."
    ),
)
def get_analytics_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AnalyticsSummaryResponse:
    """
    Compute pipeline analytics for the currently authenticated user.

    All DB queries run against the user's own leads and email drafts only.
    No external calls are made.
    """
    # ── Lead counts ───────────────────────────────────────────────────────────
    base_q = db.query(Lead).filter(Lead.owner_id == current_user.id)

    total_leads: int = base_q.count()

    qualified_leads: int = base_q.filter(Lead.status == "qualified").count()

    # Disqualified = archived status OR classification stored as 'disqualify'
    disqualified_leads: int = (
        base_q
        .filter(
            (Lead.status == "archived") | (Lead.classification == "disqualify")
        )
        .count()
    )

    new_leads: int = base_q.filter(Lead.status == "new").count()
    contacted_leads: int = base_q.filter(Lead.status == "contacted").count()
    nurture_leads: int = base_q.filter(Lead.status == "nurture").count()

    # ── Average score (only for leads that have been scored) ──────────────────
    avg_score_result = (
        db.query(func.avg(Lead.score))
        .filter(Lead.owner_id == current_user.id, Lead.score.isnot(None))
        .scalar()
    )
    avg_score: float = float(avg_score_result) if avg_score_result is not None else 0.0

    # ── Email draft counts ────────────────────────────────────────────────────
    draft_base_q = db.query(EmailDraft).filter(EmailDraft.owner_id == current_user.id)

    total_outreach: int = draft_base_q.count()
    sent_outreach: int = draft_base_q.filter(EmailDraft.sent == True).count()  # noqa: E712
    draft_outreach: int = (
        draft_base_q
        .filter(EmailDraft.sent == False, EmailDraft.approved == False)  # noqa: E712
        .count()
    )

    # ── Rates ─────────────────────────────────────────────────────────────────
    qualification_rate: float = (
        round(qualified_leads / total_leads * 100, 2) if total_leads > 0 else 0.0
    )

    return AnalyticsSummaryResponse(
        total_leads=total_leads,
        qualified_leads=qualified_leads,
        disqualified_leads=disqualified_leads,
        new_leads=new_leads,
        contacted_leads=contacted_leads,
        nurture_leads=nurture_leads,
        total_outreach=total_outreach,
        sent_outreach=sent_outreach,
        draft_outreach=draft_outreach,
        replied_outreach=0,
        qualification_rate=qualification_rate,
        reply_rate=0.0,
        avg_score=round(avg_score, 2),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/pipeline
# ═══════════════════════════════════════════════════════════════════════════════

@router.get(
    "/pipeline",
    response_model=PipelineStatusResponse,
    summary="Lead counts grouped by lifecycle status",
    description=(
        "Returns a dict mapping each lead status to its count for the "
        "authenticated user. Useful for pipeline visualisation / funnel charts."
    ),
)
def get_pipeline_breakdown(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PipelineStatusResponse:
    """
    Return a status → count breakdown of the user's leads.

    Only statuses that have at least one lead are included in the response.
    The frontend can treat missing keys as zero.
    """
    rows = (
        db.query(Lead.status, func.count(Lead.id).label("cnt"))
        .filter(Lead.owner_id == current_user.id)
        .group_by(Lead.status)
        .all()
    )
    pipeline: dict[str, int] = {status: cnt for status, cnt in rows}

    return PipelineStatusResponse(pipeline=pipeline)
