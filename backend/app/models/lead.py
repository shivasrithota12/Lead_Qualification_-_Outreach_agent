"""
Lead model — represents a sales prospect ingested into the system.

Classification values  : hot | warm | cold
Status values          : new | contacted | qualified | disqualified | converted
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database.base import Base


class Lead(Base):
    __tablename__ = "leads"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    # ── Ownership ─────────────────────────────────────────────────────────────
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Contact info ──────────────────────────────────────────────────────────
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    email: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
        nullable=True,
    )
    phone: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # ── Company info ──────────────────────────────────────────────────────────
    company: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    job_title: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    industry: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    company_size: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="e.g. '1-10', '11-50', '51-200', '201-500', '500+'",
    )

    # ── AI qualification ──────────────────────────────────────────────────────
    buying_signals: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        comment="Structured signals extracted by the AI agent, e.g. {visited_pricing: true}",
    )
    score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
        comment="AI qualification score 0–100",
    )
    classification: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="hot | warm | cold",
    )

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    status: Mapped[str] = mapped_column(
        String(50),
        default="new",
        nullable=False,
        index=True,
        comment="new | contacted | qualified | disqualified | converted",
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    owner: Mapped["User"] = relationship(
        "User",
        back_populates="leads",
        lazy="select",
    )
    email_drafts: Mapped[list["EmailDraft"]] = relationship(
        "EmailDraft",
        back_populates="lead",
        cascade="all, delete-orphan",
        lazy="select",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="lead",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<Lead id={self.id} name={self.name!r} "
            f"status={self.status!r} score={self.score}>"
        )
