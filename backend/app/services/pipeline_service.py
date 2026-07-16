"""
Lead Processing Pipeline Service
─────────────────────────────────
Orchestrates the full AI qualification workflow for a single lead:

  Step 1 – EnrichmentService     → EnrichedLead
  Step 2 – ICPMatcher            → ICPMatchResult
  Step 3 – QualificationAgent    → QualificationResult
  Step 4 – RoutingAgent          → RoutingResult
  Step 5 – EmailDraftAgent       → EmailDraftResult   (HOT leads only)

Design rules
────────────
• The entire pipeline runs inside one open SQLAlchemy transaction.
  On any step failure the caller (the API route) calls db.rollback().
• This service never calls db.commit() — the API route does.
• All audit entries go through AuditService.
• Processing time is measured in wall-clock milliseconds.
• The service is a plain async function — no class needed.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.agents.email_draft_agent import EmailDraftAgent, EmailDraftResult
from app.agents.qualification_agent import QualificationAgent, QualificationResult
from app.agents.routing_agent import RoutingAgent, RoutingResult
from app.config import settings
from app.config.icp import ICPMatchResult, icp_matcher
from app.models.audit_log import AuditLog
from app.models.lead import Lead
from app.services.audit_service import AuditService
from app.services.enrichment_service import EnrichedLead, EnrichmentService

logger = logging.getLogger(__name__)


# ── Pipeline result ───────────────────────────────────────────────────────────

@dataclass
class PipelineResult:
    """
    Complete output of one pipeline run.

    Attributes:
        lead_id:             UUID of the processed lead.
        score:               AI qualification score (0–100).
        classification:      HOT | NURTURE | DISQUALIFY
        route:               Same as classification (routing decision).
        lead_status:         Final status written to the Lead row.
        email_draft_id:      UUID of the generated EmailDraft, or None.
        audit_log_ids:       UUIDs of every AuditLog written during this run.
        processing_time_ms:  Wall-clock duration of the pipeline in ms.
    """
    lead_id:            uuid.UUID
    score:              int
    classification:     str
    route:              str
    lead_status:        str
    email_draft_id:     uuid.UUID | None
    audit_log_ids:      list[uuid.UUID] = field(default_factory=list)
    processing_time_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "lead_id":            str(self.lead_id),
            "score":              self.score,
            "classification":     self.classification,
            "route":              self.route,
            "lead_status":        self.lead_status,
            "email_draft_id":     str(self.email_draft_id) if self.email_draft_id else None,
            "audit_log_ids":      [str(a) for a in self.audit_log_ids],
            "processing_time_ms": self.processing_time_ms,
        }


# ── Pipeline orchestrator ─────────────────────────────────────────────────────

async def run_pipeline(
    lead: Lead,
    db: Session,
    owner_id: uuid.UUID,
) -> PipelineResult:
    """
    Run the full AI qualification pipeline for *lead*.

    The function only flushes — it never commits.  The caller must commit
    on success or roll back on failure.

    Args:
        lead:     The Lead ORM instance to process (already loaded & verified).
        db:       Open SQLAlchemy Session.
        owner_id: UUID of the authenticated user (recorded in audit logs).

    Returns:
        :class:`PipelineResult`

    Raises:
        Any exception from enrichment, qualification, routing, or draft
        generation propagates up unchanged so the caller can roll back.
    """
    t_start = time.monotonic()
    audit_ids: list[uuid.UUID] = []

    def _track(log: AuditLog) -> AuditLog:
        audit_ids.append(log.id)
        return log

    # ── Step 1: Enrichment ────────────────────────────────────────────────────
    logger.info("[pipeline] step=enrich lead=%s", lead.id)
    enrichment_svc = EnrichmentService()
    enriched: EnrichedLead = enrichment_svc.enrich_lead(lead)

    # Persist enrichment data back to the lead
    if not lead.industry:
        lead.industry = enriched.industry
    if not lead.company_size:
        lead.company_size = enriched.company_size
    if not lead.job_title:
        lead.job_title = enriched.role
    if not lead.buying_signals:
        lead.buying_signals = enriched.buying_signals

    db.flush()

    # ── Step 2: ICP matching ──────────────────────────────────────────────────
    logger.info("[pipeline] step=icp_match lead=%s", lead.id)
    icp_result: ICPMatchResult = icp_matcher.matches_icp(enriched.to_dict())

    # ── Step 3: AI Qualification ──────────────────────────────────────────────
    logger.info("[pipeline] step=qualify lead=%s", lead.id)
    qual_agent = QualificationAgent(
        api_key=settings.OPENAI_API_KEY,
        model=settings.OPENAI_MODEL,
    )
    qualification: QualificationResult = await qual_agent.qualify(
        lead=lead.__dict__,
        enrichment=enriched.to_dict(),
        icp_match=icp_result.to_dict(),
    )

    # Persist score and classification on the lead
    lead.score          = float(qualification.score)
    lead.classification = qualification.classification.lower()
    db.flush()

    _track(AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=owner_id,
        action="lead_scored",
        reason=f"AI score: {qualification.score}/100 — {qualification.classification}.",
        metadata={
            "score":          qualification.score,
            "classification": qualification.classification,
            "reason":         qualification.reason,
            "icp_score":      icp_result.match_score,
        },
    ))

    # ── Step 4: Routing ───────────────────────────────────────────────────────
    logger.info("[pipeline] step=route lead=%s classification=%s",
                lead.id, qualification.classification)

    routing_agent = RoutingAgent(db=db)
    routing: RoutingResult = await routing_agent.route(lead, qualification)

    # RoutingAgent already flushed its own audit logs; collect their IDs
    for log in (
        db.query(AuditLog)
        .filter(
            AuditLog.lead_id == lead.id,
            AuditLog.id.notin_(audit_ids),
        )
        .all()
    ):
        audit_ids.append(log.id)

    _track(AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=owner_id,
        action="lead_routed",
        reason=f"Lead routed as {routing.route}: {routing.action}.",
        metadata={"route": routing.route, "lead_status": routing.lead_status},
    ))

    # ── Step 5: Email draft (HOT only) ────────────────────────────────────────
    email_draft_id: uuid.UUID | None = routing.email_draft_id

    if qualification.classification.upper() == "HOT" and email_draft_id is None:
        logger.info("[pipeline] step=email_draft lead=%s", lead.id)
        draft_agent = EmailDraftAgent(
            api_key=settings.OPENAI_API_KEY,
            db=db,
            model=settings.OPENAI_MODEL,
        )
        draft_result: EmailDraftResult = await draft_agent.generate(
            lead=lead,
            enrichment=enriched.to_dict(),
            qualification=qualification,
        )
        email_draft_id = draft_result.draft_id

        _track(AuditService.log_action(
            db,
            lead_id=lead.id,
            user_id=owner_id,
            action="email_draft_created",
            reason="Email draft generated by EmailDraftAgent for HOT lead.",
            metadata={"draft_id": str(email_draft_id)},
        ))

    processing_ms = int((time.monotonic() - t_start) * 1000)
    logger.info(
        "[pipeline] complete lead=%s score=%s classification=%s ms=%d",
        lead.id, qualification.score, qualification.classification, processing_ms,
    )

    return PipelineResult(
        lead_id=lead.id,
        score=qualification.score,
        classification=qualification.classification,
        route=routing.route,
        lead_status=lead.status,
        email_draft_id=email_draft_id,
        audit_log_ids=audit_ids,
        processing_time_ms=processing_ms,
    )
