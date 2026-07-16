"""
AuditLog model — immutable record of every significant action taken on a Lead.

Column guide
────────────
  lead_id        – the lead this event relates to (required)
  user_id        – the user who triggered the action (optional; NULL for system events)
  action         – machine-readable identifier (see VALID_ACTIONS in audit_service.py)
  reason         – human-readable explanation or AI rationale
  event_metadata – arbitrary JSON payload for context-specific detail
                   (Python attribute name; DB column is still "metadata")
  timestamp      – UTC server time set on INSERT (never updated)

Note: SQLAlchemy's DeclarativeBase reserves the name ``metadata`` as a class
attribute pointing to the table's MetaData object.  We therefore use the
Python attribute name ``event_metadata`` with ``name="metadata"`` in
``mapped_column`` so the database column retains the original name.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    # ── Foreign keys ──────────────────────────────────────────────────────────
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        # Intentionally no FK — users may be deleted; logs are kept forever.
        nullable=True,
        index=True,
        comment="ID of the user who triggered the action (NULL for system/AI events)",
    )

    # ── Event data ────────────────────────────────────────────────────────────
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Machine-readable action identifier (see AuditService.VALID_ACTIONS)",
    )
    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Human-readable explanation or AI rationale for the action",
    )
    # 'metadata' is reserved by SQLAlchemy's DeclarativeBase.
    # Python attribute is 'event_metadata'; DB column is still named 'metadata'.
    event_metadata: Mapped[dict | None] = mapped_column(
        "metadata",          # <-- actual DB column name
        JSON,
        nullable=True,
        comment="Optional structured context for the event (e.g. old/new values)",
    )

    # ── Timestamp ─────────────────────────────────────────────────────────────
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    lead: Mapped["Lead"] = relationship(
        "Lead",
        back_populates="audit_logs",
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<AuditLog id={self.id} lead_id={self.lead_id} "
            f"action={self.action!r} user_id={self.user_id}>"
        )
