"""
EmailDraft model — AI-generated outreach email attached to a Lead.

Lifecycle: draft is generated → optionally edited → approved → sent.
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database.base import Base


class EmailDraft(Base):
    __tablename__ = "email_drafts"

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
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Email content ─────────────────────────────────────────────────────────
    subject: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    body: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Workflow flags ────────────────────────────────────────────────────────
    approved: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="User has reviewed and approved this draft",
    )
    sent: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Draft has been dispatched to the lead",
    )
    edited: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="True if the user modified the AI-generated content",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="UTC timestamp when the email was successfully dispatched",
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    lead: Mapped["Lead"] = relationship(
        "Lead",
        back_populates="email_drafts",
        lazy="select",
    )
    owner: Mapped["User"] = relationship(
        "User",
        back_populates="email_drafts",
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<EmailDraft id={self.id} lead_id={self.lead_id} "
            f"approved={self.approved} sent={self.sent}>"
        )
