"""
OutreachMessage model — legacy AI-generated outreach email attached to a Lead.

Note: The active email workflow uses the EmailDraft model + EmailDraftAgent.
      This model is retained for schema completeness and potential future use
      (e.g. tracking open/reply events, provider webhooks).

Status values:
    draft | sent | opened | replied
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database.base import Base  # consistent with all other model files

# Valid status values
OUTREACH_STATUS_DRAFT = "draft"
OUTREACH_STATUS_SENT = "sent"
OUTREACH_STATUS_OPENED = "opened"
OUTREACH_STATUS_REPLIED = "replied"

OUTREACH_STATUSES = (
    OUTREACH_STATUS_DRAFT,
    OUTREACH_STATUS_SENT,
    OUTREACH_STATUS_OPENED,
    OUTREACH_STATUS_REPLIED,
)


class OutreachMessage(Base):
    """SQLAlchemy ORM model for AI-generated outreach emails."""

    __tablename__ = "outreach_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Email content
    subject: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    body: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Tracking
    status: Mapped[str] = mapped_column(
        String(50),
        default=OUTREACH_STATUS_DRAFT,
        nullable=False,
        index=True,
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Audit timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships — no back_populates because Lead and User models
    # don't declare the reverse side (outreach_messages).
    # Use viewonly=True so SQLAlchemy doesn't attempt cascade writes.
    lead: Mapped["Lead"] = relationship(  # noqa: F821
        "Lead",
        foreign_keys=[lead_id],
        lazy="select",
        viewonly=True,
    )
    owner: Mapped["User"] = relationship(  # noqa: F821
        "User",
        foreign_keys=[owner_id],
        lazy="select",
        viewonly=True,
    )

    def __repr__(self) -> str:
        return (
            f"<OutreachMessage id={self.id} lead_id={self.lead_id} "
            f"status={self.status!r}>"
        )
