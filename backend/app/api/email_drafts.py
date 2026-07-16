"""
Human Approval Workflow — Email Draft API
─────────────────────────────────────────
Endpoints:
  GET  /api/email-drafts                    – List current user's drafts
  GET  /api/email-drafts/{draft_id}         – Draft detail with lead + audit log
  PUT  /api/email-drafts/{draft_id}/edit    – Edit subject/body
  PUT  /api/email-drafts/{draft_id}/approve – Approve, send, commit
  PUT  /api/email-drafts/{draft_id}/reject  – Reject (no send)

All endpoints require Bearer auth.  Only the draft owner may act on it.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.core.deps import get_current_user, get_db
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.models.user import User
from app.schemas.email_draft import (
    ApproveResponse,
    EmailDraftDetailResponse,
    EmailDraftEditRequest,
    EmailDraftListResponse,
    EmailDraftResponse,
)
from app.services.audit_service import AuditService
from app.services.email_service import (
    EmailService,
    EmailServiceError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/email-drafts", tags=["email-drafts"])

_STATUS_APPROVED_MAP: dict[str, tuple[bool, bool]] = {
    "pending":  (False, False),
    "approved": (True,  False),
    "sent":     (True,  True),
    "rejected": (False, False),
}


# ── Shared helpers ────────────────────────────────────────────────────────────

def _get_draft_or_404(
    draft_id: uuid.UUID,
    owner_id: uuid.UUID,
    db: Session,
) -> EmailDraft:
    draft = (
        db.query(EmailDraft)
        .filter(EmailDraft.id == draft_id, EmailDraft.owner_id == owner_id)
        .first()
    )
    if draft is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Email draft {draft_id} not found.",
        )
    return draft


def _build_email_service() -> EmailService:
    return EmailService.from_settings(settings)


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/email-drafts
# ═══════════════════════════════════════════════════════════════════════════════

@router.get("", response_model=EmailDraftListResponse, summary="List email drafts")
def list_drafts(
    skip:         int = Query(default=0, ge=0),
    limit:        int = Query(default=20, ge=1, le=200),
    filter_by:    str | None = Query(default=None, alias="filter",
                                     description="pending | approved | sent | rejected"),
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> EmailDraftListResponse:
    q = db.query(EmailDraft).filter(EmailDraft.owner_id == current_user.id)

    if filter_by and filter_by in _STATUS_APPROVED_MAP:
        approved_val, sent_val = _STATUS_APPROVED_MAP[filter_by]
        q = q.filter(EmailDraft.approved == approved_val, EmailDraft.sent == sent_val)

    total: int = q.count()
    items = q.order_by(EmailDraft.created_at.desc()).offset(skip).limit(limit).all()
    return EmailDraftListResponse(total=total, skip=skip, limit=limit, items=items)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/email-drafts/{draft_id}
# ═══════════════════════════════════════════════════════════════════════════════

@router.get("/{draft_id}", response_model=EmailDraftDetailResponse,
            summary="Get a single draft with lead info and audit history")
def get_draft(
    draft_id:     uuid.UUID,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> EmailDraft:
    draft = (
        db.query(EmailDraft)
        .options(selectinload(EmailDraft.lead).selectinload(Lead.audit_logs))
        .filter(EmailDraft.id == draft_id, EmailDraft.owner_id == current_user.id)
        .first()
    )
    if draft is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Email draft {draft_id} not found.")
    return draft


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/edit
# ═══════════════════════════════════════════════════════════════════════════════

@router.put("/{draft_id}/edit", response_model=EmailDraftResponse, summary="Edit draft")
def edit_draft(
    draft_id:     uuid.UUID,
    payload:      EmailDraftEditRequest,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> EmailDraft:
    draft = _get_draft_or_404(draft_id, current_user.id, db)

    if draft.sent:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Cannot edit a draft that has already been sent.")

    draft.subject = payload.subject
    draft.body    = payload.body
    draft.edited  = True

    AuditService.log_action(
        db,
        lead_id=draft.lead_id,
        user_id=current_user.id,
        action="draft_edited",
        reason=f"Draft {draft_id} subject/body updated by owner.",
        metadata={"draft_id": str(draft_id)},
    )
    db.commit()
    db.refresh(draft)
    return draft


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/approve
# ═══════════════════════════════════════════════════════════════════════════════

@router.put("/{draft_id}/approve", response_model=ApproveResponse,
            summary="Approve and send a draft")
async def approve_draft(
    draft_id:     uuid.UUID,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> dict:
    draft = _get_draft_or_404(draft_id, current_user.id, db)

    if draft.approved:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Draft has already been approved.")
    if draft.sent:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Draft has already been sent.")

    lead = db.query(Lead).filter(Lead.id == draft.lead_id).first()
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Associated lead not found.")
    recipient = getattr(lead, "email", None)
    if not recipient:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Lead has no email address — cannot send.")

    try:
        with db.begin_nested():
            draft.approved = True

            svc = _build_email_service()
            send_result = await svc.send_email(
                recipient=recipient,
                subject=draft.subject or "(no subject)",
                body=draft.body or "",
                draft=draft,
            )

            draft.sent    = True
            draft.sent_at = send_result.sent_at

            AuditService.log_action(
                db,
                lead_id=draft.lead_id,
                user_id=current_user.id,
                action="email_sent",
                reason=f"Draft {draft_id} sent via {send_result.provider}.",
                metadata={
                    "draft_id":   str(draft_id),
                    "message_id": send_result.message_id,
                    "provider":   send_result.provider,
                    "recipient":  recipient,
                },
            )
    except (EmailServiceError, Exception) as exc:
        logger.error("send_email failed for draft %s: %s", draft_id, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=f"Email provider error: {exc}")

    db.commit()
    db.refresh(draft)

    return {
        **EmailDraftResponse.model_validate(draft).model_dump(),
        "message_id": send_result.message_id,
        "provider":   send_result.provider,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/reject
# ═══════════════════════════════════════════════════════════════════════════════

@router.put("/{draft_id}/reject", response_model=EmailDraftResponse, summary="Reject a draft")
def reject_draft(
    draft_id:     uuid.UUID,
    db:           Session = Depends(get_db),
    current_user: User    = Depends(get_current_user),
) -> EmailDraft:
    draft = _get_draft_or_404(draft_id, current_user.id, db)

    if draft.sent:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Cannot reject a draft that has already been sent.")

    draft.approved = False
    draft.sent     = False

    AuditService.log_action(
        db,
        lead_id=draft.lead_id,
        user_id=current_user.id,
        action="draft_rejected",
        reason=f"Draft {draft_id} rejected by owner.",
        metadata={"draft_id": str(draft_id)},
    )
    db.commit()
    db.refresh(draft)
    return draft
