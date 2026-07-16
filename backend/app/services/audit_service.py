"""
Audit Service
─────────────
Centralises all AuditLog creation so that:

• Every log has a consistent schema (timestamp, user_id, lead_id, action,
  reason, metadata).
• Action strings are validated against a known allowlist — typos fail loudly
  rather than silently writing invalid data.
• All callers (agents, API routers) use the same code path, making it
  trivial to add cross-cutting concerns (e.g. async fan-out, SIEM export)
  later without touching every call site.

Usage
─────
    from app.services.audit_service import AuditService

    log = AuditService.log_action(
        db,
        lead_id=lead.id,
        user_id=current_user.id,   # None for system/AI events
        action="lead_created",
        reason="Lead added manually by user.",
        metadata={"source": "csv_import"},
    )
    # log is flushed (not committed); caller commits when ready.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog

# ── Valid action registry ─────────────────────────────────────────────────────
# Extend this set when you add new workflow events.

VALID_ACTIONS: frozenset[str] = frozenset(
    {
        # Lead lifecycle
        "lead_created",
        "lead_updated",
        "lead_archived",
        "lead_scored",
        "lead_routed",
        # Routing outcomes
        "routed_hot",
        "routed_nurture",
        "routed_disqualify",
        # Email draft workflow
        "email_draft_created",
        "draft_edited",
        "draft_rejected",
        "email_sent",
    }
)


class AuditService:
    """
    Stateless service for creating AuditLog records.

    All methods are *class methods* — no instance is required.
    """

    @classmethod
    def log_action(
        cls,
        db: Session,
        *,
        lead_id: uuid.UUID,
        action: str,
        reason: str | None = None,
        user_id: uuid.UUID | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLog:
        """
        Create and flush an AuditLog row inside the current session.

        The row is flushed (so its ``id`` is populated and it is visible within
        the transaction) but **not committed** — the caller controls the
        transaction boundary.

        Args:
            db:       Open SQLAlchemy Session.
            lead_id:  UUID of the related Lead.
            action:   Event identifier.  Must be a member of
                      :data:`VALID_ACTIONS`; raises ``ValueError`` otherwise.
            reason:   Human-readable explanation (optional).
            user_id:  UUID of the acting user (``None`` for system/AI events).
            metadata: Arbitrary JSON-serialisable dict for extra context.

        Returns:
            The newly created and flushed :class:`~app.models.audit_log.AuditLog`.

        Raises:
            ValueError: If *action* is not in :data:`VALID_ACTIONS`.
        """
        if action not in VALID_ACTIONS:
            raise ValueError(
                f"Unknown audit action {action!r}. "
                f"Valid actions: {sorted(VALID_ACTIONS)}"
            )

        log = AuditLog(
            lead_id=lead_id,
            user_id=user_id,
            action=action,
            reason=reason,
            event_metadata=metadata,  # 'metadata' is reserved by SQLAlchemy; attribute is event_metadata
        )
        db.add(log)
        db.flush()
        return log
