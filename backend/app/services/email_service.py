"""
Email Service
─────────────
Provider-based email sending with guard-rails that prevent sending unapproved
or already-sent drafts.

Architecture
────────────
    BaseEmailProvider   (abstract interface)
         │
         ├── MockEmailProvider    – in-memory simulation, no network
         ├── GmailProvider        – stub, raises NotImplementedError
         └── SendGridProvider     – stub, raises NotImplementedError

    EmailService
         └── send_email(recipient, subject, body, draft) → SendResult

Provider selection
──────────────────
``EmailService.from_settings(settings)`` reads ``settings.EMAIL_PROVIDER``
("mock" | "gmail" | "sendgrid") and instantiates the right provider.

Guard-rails (enforced before ANY provider call)
───────────────────────────────────────────────
• ``draft.approved is False``  → raises ``DraftNotApprovedError``
• ``draft.sent is True``       → raises ``DraftAlreadySentError``

On success the caller is responsible for:
  1. Setting ``draft.sent = True`` and ``draft.sent_at = result.sent_at``.
  2. Calling ``db.commit()``.
  (Keeping DB writes out of the service keeps it easy to unit-test.)

Usage
─────
    svc = EmailService.from_settings(settings)
    result = await svc.send_email(
        recipient="lead@acme.com",
        subject="Quick question",
        body="Hi there...",
        draft=draft_orm_obj,
    )
    draft.sent = True
    draft.sent_at = result.sent_at
    db.commit()
    print(result.to_dict())
"""
from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# Custom exceptions
# ═══════════════════════════════════════════════════════════════════════════════

class EmailServiceError(Exception):
    """Base class for all email-service errors."""


class DraftNotApprovedError(EmailServiceError):
    """Raised when attempting to send a draft that has not been approved."""


class DraftAlreadySentError(EmailServiceError):
    """Raised when attempting to send a draft that was already sent."""


class ProviderError(EmailServiceError):
    """Raised when the underlying email provider encounters an error."""


# ═══════════════════════════════════════════════════════════════════════════════
# Result dataclass
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class SendResult:
    """
    Returned by every successful ``send_email`` call.

    Attributes:
        success:     Always ``True`` on a successful send.
        provider:    Name of the provider used (e.g. ``"mock"``).
        message_id:  Provider-assigned message identifier.
        sent_at:     UTC timestamp of the send.
    """
    success:    bool
    provider:   str
    message_id: str
    sent_at:    datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "success":    self.success,
            "provider":   self.provider,
            "message_id": self.message_id,
            "sent_at":    self.sent_at.isoformat(),
        }


# ═══════════════════════════════════════════════════════════════════════════════
# Provider base class
# ═══════════════════════════════════════════════════════════════════════════════

class BaseEmailProvider(ABC):
    """
    Minimal interface every email provider must implement.

    Subclasses must override ``send`` and ``provider_name``.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Short identifier returned in ``SendResult.provider``."""

    @abstractmethod
    async def send(
        self,
        recipient: str,
        subject: str,
        body: str,
    ) -> SendResult:
        """
        Dispatch a single email.

        Args:
            recipient: Destination email address.
            subject:   Email subject line.
            body:      Plain-text email body.

        Returns:
            :class:`SendResult` on success.

        Raises:
            :class:`ProviderError` on delivery failure.
        """


# ═══════════════════════════════════════════════════════════════════════════════
# Mock provider
# ═══════════════════════════════════════════════════════════════════════════════

class MockEmailProvider(BaseEmailProvider):
    """
    In-memory mock provider — simulates a successful send with no network calls.

    Stores a log of sent emails in ``self.sent_emails`` for test assertions.
    """

    def __init__(self) -> None:
        # Mutable list intentionally: allows test code to inspect sent messages.
        self.sent_emails: list[dict[str, Any]] = []

    @property
    def provider_name(self) -> str:
        return "mock"

    async def send(
        self,
        recipient: str,
        subject: str,
        body: str,
    ) -> SendResult:
        message_id = f"mock-{uuid.uuid4().hex}"
        sent_at    = datetime.now(timezone.utc)

        self.sent_emails.append({
            "recipient":  recipient,
            "subject":    subject,
            "body":       body,
            "message_id": message_id,
            "sent_at":    sent_at,
        })

        logger.info(
            "[MockEmailProvider] Sent to %s | message_id=%s", recipient, message_id
        )

        return SendResult(
            success=True,
            provider=self.provider_name,
            message_id=message_id,
            sent_at=sent_at,
        )


# ═══════════════════════════════════════════════════════════════════════════════
# Gmail provider (stub)
# ═══════════════════════════════════════════════════════════════════════════════

class GmailProvider(BaseEmailProvider):
    """
    Gmail provider stub.

    To implement:
    1. Install ``google-auth`` and ``google-api-python-client``.
    2. Use the Gmail API with OAuth2 credentials or an App Password + SMTP.
    3. Replace ``NotImplementedError`` with the real send logic.

    Required settings:
        GMAIL_USER         – sender Gmail address
        GMAIL_APP_PASSWORD – 16-character App Password (2FA must be enabled)
    """

    def __init__(self, user: str, app_password: str) -> None:
        self._user         = user
        self._app_password = app_password

    @property
    def provider_name(self) -> str:
        return "gmail"

    async def send(
        self,
        recipient: str,
        subject: str,
        body: str,
    ) -> SendResult:
        raise NotImplementedError(
            "GmailProvider is a stub. "
            "Implement using smtplib + SSL or the Gmail API."
        )


# ═══════════════════════════════════════════════════════════════════════════════
# SendGrid provider (stub)
# ═══════════════════════════════════════════════════════════════════════════════

class SendGridProvider(BaseEmailProvider):
    """
    SendGrid provider stub.

    To implement:
    1. Install ``sendgrid`` (``pip install sendgrid==6.*``).
    2. Use ``sendgrid.SendGridAPIClient`` with ``SENDGRID_API_KEY``.
    3. Replace ``NotImplementedError`` with the real send logic.

    Required settings:
        SENDGRID_API_KEY    – API key from SendGrid dashboard
        SENDGRID_FROM_EMAIL – verified sender email address
    """

    def __init__(self, api_key: str, from_email: str) -> None:
        self._api_key    = api_key
        self._from_email = from_email

    @property
    def provider_name(self) -> str:
        return "sendgrid"

    async def send(
        self,
        recipient: str,
        subject: str,
        body: str,
    ) -> SendResult:
        raise NotImplementedError(
            "SendGridProvider is a stub. "
            "Implement using the sendgrid Python SDK."
        )


# ═══════════════════════════════════════════════════════════════════════════════
# EmailService
# ═══════════════════════════════════════════════════════════════════════════════

class EmailService:
    """
    Thin service layer that enforces business rules before delegating to a
    :class:`BaseEmailProvider`.

    Args:
        provider: Concrete provider instance to use for sending.

    Example::

        svc = EmailService.from_settings(settings)
        result = await svc.send_email(
            recipient="lead@example.com",
            subject="Quick question",
            body="Hi there...",
            draft=draft,
        )
    """

    def __init__(self, provider: BaseEmailProvider) -> None:
        self._provider = provider

    # ── Factory ───────────────────────────────────────────────────────────────

    @classmethod
    def from_settings(cls, settings: Any) -> "EmailService":
        """
        Construct an ``EmailService`` from application settings.

        Reads ``settings.EMAIL_PROVIDER`` and instantiates the matching provider.

        Raises:
            ValueError: For unknown provider names.
        """
        name = (getattr(settings, "EMAIL_PROVIDER", "mock") or "mock").lower().strip()

        if name == "mock":
            provider: BaseEmailProvider = MockEmailProvider()
        elif name == "gmail":
            provider = GmailProvider(
                user=getattr(settings, "GMAIL_USER", ""),
                app_password=getattr(settings, "GMAIL_APP_PASSWORD", ""),
            )
        elif name == "sendgrid":
            provider = SendGridProvider(
                api_key=getattr(settings, "SENDGRID_API_KEY", ""),
                from_email=getattr(settings, "SENDGRID_FROM_EMAIL", "noreply@example.com"),
            )
        else:
            raise ValueError(
                f"Unknown EMAIL_PROVIDER {name!r}. "
                "Valid values: 'mock', 'gmail', 'sendgrid'."
            )

        logger.info("EmailService initialised with provider=%r", name)
        return cls(provider=provider)

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def provider_name(self) -> str:
        """Name of the active provider."""
        return self._provider.provider_name

    async def send_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        draft: Any,          # EmailDraft ORM instance (typed as Any to avoid circular imports)
    ) -> SendResult:
        """
        Send an email after validating the draft state.

        Guard-rails (checked before any provider call):
        - ``draft.approved is False`` → raises :class:`DraftNotApprovedError`
        - ``draft.sent is True``      → raises :class:`DraftAlreadySentError`

        Args:
            recipient: Destination email address.
            subject:   Subject line (overrides ``draft.subject`` if caller prefers).
            body:      Email body (overrides ``draft.body`` if caller prefers).
            draft:     The ``EmailDraft`` ORM instance associated with this send.

        Returns:
            :class:`SendResult`

        Raises:
            :class:`DraftNotApprovedError`:  Draft has not been approved.
            :class:`DraftAlreadySentError`:  Draft was already sent.
            :class:`ProviderError`:          Provider-level delivery failure.
            ValueError:                      Missing or invalid inputs.
        """
        # ── Guard-rails ───────────────────────────────────────────────────────
        if not draft.approved:
            raise DraftNotApprovedError(
                f"Draft {draft.id} has not been approved. "
                "Approve it before sending."
            )

        if draft.sent:
            raise DraftAlreadySentError(
                f"Draft {draft.id} was already sent. "
                "Duplicate sends are not allowed."
            )

        # ── Basic input validation ────────────────────────────────────────────
        if not recipient or not isinstance(recipient, str):
            raise ValueError("recipient must be a non-empty string.")
        if not subject or not isinstance(subject, str):
            raise ValueError("subject must be a non-empty string.")
        if not body or not isinstance(body, str):
            raise ValueError("body must be a non-empty string.")

        # ── Delegate to provider ──────────────────────────────────────────────
        logger.info(
            "Sending email via %r | draft=%s recipient=%s",
            self._provider.provider_name, draft.id, recipient,
        )

        result = await self._provider.send(
            recipient=recipient,
            subject=subject,
            body=body,
        )

        logger.info(
            "Email sent | message_id=%s provider=%s",
            result.message_id, result.provider,
        )
        return result
