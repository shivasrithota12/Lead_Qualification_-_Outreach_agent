"""
Lead Processing Pipeline API
─────────────────────────────
POST /api/leads/{lead_id}/process

Runs the complete AI qualification pipeline for a single lead in one
atomic transaction.  On any step failure the transaction is rolled back
and a structured error response is returned.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models.lead import Lead
from app.models.user import User
from app.services.pipeline_service import PipelineResult, run_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/leads", tags=["pipeline"])


# ── Response schema ───────────────────────────────────────────────────────────

class ProcessLeadResponse(BaseModel):
    lead_id:            str
    score:              int
    classification:     str
    route:              str
    lead_status:        str
    email_draft_id:     str | None
    audit_log_ids:      list[str]
    processing_time_ms: int


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.post(
    "/{lead_id}/process",
    response_model=ProcessLeadResponse,
    status_code=status.HTTP_200_OK,
    summary="Run the full AI qualification pipeline for a lead",
    description=(
        "Processes a lead through Enrichment → ICP Matching → "
        "AI Qualification → Routing → (optionally) Email Draft Generation. "
        "The entire pipeline runs in a single database transaction; "
        "all changes are rolled back if any step fails."
    ),
)
async def process_lead(
    lead_id:      uuid.UUID,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> ProcessLeadResponse:
    """
    Run the complete AI qualification pipeline for **lead_id**.

    **Ownership**: Only the lead's owner may trigger processing.

    **Idempotency**: The pipeline can be re-run; each run overwrites the
    previous score/classification and appends new audit entries.

    **Errors**:
    - ``404`` — lead not found or not owned by the caller.
    - ``409`` — lead is archived (cannot process archived leads).
    - ``500`` — unexpected pipeline failure (all DB changes rolled back).
    """
    # ── Load and verify ownership ─────────────────────────────────────────────
    lead: Lead | None = (
        db.query(Lead)
        .filter(Lead.id == lead_id, Lead.owner_id == current_user.id)
        .first()
    )
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} not found.",
        )

    # ── Guard: do not process archived leads ──────────────────────────────────
    if lead.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot process an archived lead.",
        )

    # ── Run pipeline in the open transaction ──────────────────────────────────
    try:
        result: PipelineResult = await run_pipeline(
            lead=lead,
            db=db,
            owner_id=current_user.id,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Pipeline failed for lead %s: %s", lead_id, exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Pipeline processing failed: {exc}",
        )

    return ProcessLeadResponse(**result.to_dict())
