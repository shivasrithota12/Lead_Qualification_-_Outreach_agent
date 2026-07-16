"""
Lead Routing Agent
------------------
Routes a qualified lead to the correct workflow lane based on the
QualificationResult produced by QualificationAgent.

Routing table
─────────────
  HOT        → Generate email draft (saved as pending_approval)
               + AuditService("routed_hot")
               + AuditService("email_draft_created")
  NURTURE    → Lead.status = "nurture"
               + AuditService("routed_nurture")
  DISQUALIFY → Lead.status = "archived"
               + AuditService("routed_disqualify")
               (no email draft is ever created)

All DB writes happen inside a single transaction.
If anything raises, the transaction is rolled back and the exception
propagates — the caller decides whether to surface it or retry.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.agents.qualification_agent import QualificationResult
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

ROUTE_HOT        = "HOT"
ROUTE_NURTURE    = "NURTURE"
ROUTE_DISQUALIFY = "DISQUALIFY"

STATUS_NURTURE   = "nurture"
STATUS_ARCHIVED  = "archived"
STATUS_QUALIFIED = "qualified"

ACTION_ROUTED_HOT        = "routed_hot"
ACTION_ROUTED_NURTURE    = "routed_nurture"
ACTION_ROUTED_DISQUALIFY = "routed_disqualify"
ACTION_DRAFT_CREATED     = "email_draft_created"


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RoutingResult:
    route:          str
    action:         str
    lead_status:    str
    audit_id:       uuid.UUID
    email_draft_id: Optional[uuid.UUID] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "route":           self.route,
            "action":          self.action,
            "lead_status":     self.lead_status,
            "audit_id":        str(self.audit_id),
            "email_draft_id":  str(self.email_draft_id) if self.email_draft_id else None,
        }


# ── Agent ─────────────────────────────────────────────────────────────────────

class RoutingAgent:
    """
    Routes a qualified lead and writes all side-effects in one transaction.

    Args:
        db:             Open SQLAlchemy Session. Flushes but never commits.
        outreach_agent: Object with async generate_outreach(lead_data, tone).
                        Required only for HOT leads.
        default_tone:   Tone for OutreachAgent. Defaults to "professional".
    """

    def __init__(
        self,
        db: Session,
        outreach_agent: Any = None,
        default_tone: str = "professional",
    ) -> None:
        self._db   = db
        self._oa   = outreach_agent
        self._tone = default_tone

    async def route(
        self,
        lead: Lead,
        qualification: QualificationResult,
    ) -> RoutingResult:
        """
        Apply the routing decision and write all side-effects atomically.

        Rolls back and re-raises on any exception.
        """
        try:
            with self._db.begin_nested():
                route = qualification.classification.upper()
                if route == ROUTE_HOT:
                    return await self._route_hot(lead, qualification)
                elif route == ROUTE_NURTURE:
                    return self._route_nurture(lead, qualification)
                elif route == ROUTE_DISQUALIFY:
                    return self._route_disqualify(lead, qualification)
                else:
                    raise ValueError(
                        f"Unknown classification: {qualification.classification!r}. "
                        "Expected HOT, NURTURE, or DISQUALIFY."
                    )
        except Exception:
            logger.exception("Routing failed for lead %s — re-raising.", lead.id)
            raise

    # ── Route handlers ────────────────────────────────────────────────────────

    async def _route_hot(self, lead: Lead, qualification: QualificationResult) -> RoutingResult:
        if self._oa is None:
            raise RuntimeError(
                "RoutingAgent requires an OutreachAgent to route HOT leads."
            )

        lead.status = STATUS_QUALIFIED
        lead.score  = float(qualification.score)
        self._db.flush()

        email: dict[str, str] = await self._oa.generate_outreach(
            _lead_to_dict(lead), self._tone
        )

        draft = EmailDraft(
            lead_id=lead.id,
            owner_id=lead.owner_id,
            subject=email.get("subject"),
            body=email.get("body"),
            approved=False,
            sent=False,
            edited=False,
        )
        self._db.add(draft)
        self._db.flush()

        reason_text = _format_reason(qualification.reason)

        routing_log = AuditService.log_action(
            self._db,
            lead_id=lead.id,
            action=ACTION_ROUTED_HOT,
            reason=f"Score {qualification.score}/100 — classified HOT. {reason_text}",
            metadata={"score": qualification.score, "classification": "HOT"},
        )
        AuditService.log_action(
            self._db,
            lead_id=lead.id,
            action=ACTION_DRAFT_CREATED,
            reason=f"Email draft {draft.id} created pending approval.",
            metadata={"draft_id": str(draft.id)},
        )

        logger.info("HOT lead %s routed: draft=%s audit=%s", lead.id, draft.id, routing_log.id)
        return RoutingResult(
            route=ROUTE_HOT,
            action="Draft Created",
            lead_status=lead.status,
            audit_id=routing_log.id,
            email_draft_id=draft.id,
        )

    def _route_nurture(self, lead: Lead, qualification: QualificationResult) -> RoutingResult:
        lead.status = STATUS_NURTURE
        lead.score  = float(qualification.score)

        reason_text = _format_reason(qualification.reason)
        audit = AuditService.log_action(
            self._db,
            lead_id=lead.id,
            action=ACTION_ROUTED_NURTURE,
            reason=f"Score {qualification.score}/100 — moved to nurture. {reason_text}",
            metadata={"score": qualification.score, "classification": "NURTURE"},
        )

        logger.info("NURTURE lead %s routed: audit=%s", lead.id, audit.id)
        return RoutingResult(
            route=ROUTE_NURTURE,
            action="Moved to Nurture",
            lead_status=lead.status,
            audit_id=audit.id,
            email_draft_id=None,
        )

    def _route_disqualify(self, lead: Lead, qualification: QualificationResult) -> RoutingResult:
        lead.status = STATUS_ARCHIVED
        lead.score  = float(qualification.score)

        reason_text = _format_reason(qualification.reason)
        audit = AuditService.log_action(
            self._db,
            lead_id=lead.id,
            action=ACTION_ROUTED_DISQUALIFY,
            reason=f"Score {qualification.score}/100 — disqualified. {reason_text}",
            metadata={"score": qualification.score, "classification": "DISQUALIFY"},
        )

        logger.info("DISQUALIFY lead %s routed: audit=%s", lead.id, audit.id)
        return RoutingResult(
            route=ROUTE_DISQUALIFY,
            action="Disqualified",
            lead_status=lead.status,
            audit_id=audit.id,
            email_draft_id=None,
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _lead_to_dict(lead: Lead) -> dict[str, Any]:
    return {
        "name":         getattr(lead, "name", None),
        "company":      getattr(lead, "company", None),
        "job_title":    getattr(lead, "job_title", None),
        "industry":     getattr(lead, "industry", None),
        "company_size": getattr(lead, "company_size", None),
    }


def _format_reason(reason: list[str]) -> str:
    return "; ".join(reason) if reason else "No reason provided."
