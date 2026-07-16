"""
Comprehensive tests for EmailService and all providers.

No network calls — MockEmailProvider is real, Gmail/SendGrid are stubs.
No database required — EmailDraft is simulated with MagicMock/SimpleNamespace.

Run from backend/:
    pytest tests/test_email_service.py -v
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.email_service import (
    BaseEmailProvider,
    DraftAlreadySentError,
    DraftNotApprovedError,
    EmailService,
    EmailServiceError,
    GmailProvider,
    MockEmailProvider,
    ProviderError,
    SendGridProvider,
    SendResult,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _approved_draft(**overrides) -> SimpleNamespace:
    """Return a mock EmailDraft that is approved and not yet sent."""
    defaults = dict(
        id=uuid.uuid4(),
        lead_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        subject="Quick question",
        body="Hi there, I wanted to reach out...",
        approved=True,
        sent=False,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _mock_settings(**overrides) -> SimpleNamespace:
    defaults = dict(
        EMAIL_PROVIDER="mock",
        SENDGRID_API_KEY="sg-key",
        SENDGRID_FROM_EMAIL="noreply@example.com",
        GMAIL_USER="user@gmail.com",
        GMAIL_APP_PASSWORD="app-pass",
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


RECIPIENT = "lead@acme.com"
SUBJECT   = "Quick question"
BODY      = "Hi there, I wanted to reach out..."


# ═══════════════════════════════════════════════════════════════════════════════
# SendResult
# ═══════════════════════════════════════════════════════════════════════════════

class TestSendResult:
    def _make(self, **kwargs) -> SendResult:
        defaults = dict(
            success=True,
            provider="mock",
            message_id="mock-abc123",
            sent_at=datetime.now(timezone.utc),
        )
        defaults.update(kwargs)
        return SendResult(**defaults)

    def test_to_dict_keys(self):
        d = self._make().to_dict()
        assert set(d.keys()) == {"success", "provider", "message_id", "sent_at"}

    def test_success_is_true(self):
        assert self._make().to_dict()["success"] is True

    def test_sent_at_is_iso_string(self):
        d = self._make().to_dict()
        # Must be parseable ISO format
        parsed = datetime.fromisoformat(d["sent_at"])
        assert isinstance(parsed, datetime)

    def test_provider_name_in_dict(self):
        d = self._make(provider="sendgrid").to_dict()
        assert d["provider"] == "sendgrid"

    def test_message_id_in_dict(self):
        d = self._make(message_id="abc-123").to_dict()
        assert d["message_id"] == "abc-123"

    def test_immutable(self):
        r = self._make()
        with pytest.raises((AttributeError, TypeError)):
            r.success = False  # type: ignore[misc]


# ═══════════════════════════════════════════════════════════════════════════════
# MockEmailProvider
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestMockEmailProvider:
    async def test_send_returns_send_result(self):
        provider = MockEmailProvider()
        result = await provider.send(RECIPIENT, SUBJECT, BODY)
        assert isinstance(result, SendResult)

    async def test_send_success_is_true(self):
        result = await MockEmailProvider().send(RECIPIENT, SUBJECT, BODY)
        assert result.success is True

    async def test_provider_name_is_mock(self):
        assert MockEmailProvider().provider_name == "mock"

    async def test_send_sets_provider_in_result(self):
        result = await MockEmailProvider().send(RECIPIENT, SUBJECT, BODY)
        assert result.provider == "mock"

    async def test_send_generates_message_id(self):
        result = await MockEmailProvider().send(RECIPIENT, SUBJECT, BODY)
        assert result.message_id.startswith("mock-")
        assert len(result.message_id) > 5

    async def test_message_ids_are_unique(self):
        provider = MockEmailProvider()
        r1 = await provider.send(RECIPIENT, SUBJECT, BODY)
        r2 = await provider.send(RECIPIENT, SUBJECT, BODY)
        assert r1.message_id != r2.message_id

    async def test_sent_at_is_timezone_aware(self):
        result = await MockEmailProvider().send(RECIPIENT, SUBJECT, BODY)
        assert result.sent_at.tzinfo is not None

    async def test_email_logged_in_sent_emails(self):
        provider = MockEmailProvider()
        await provider.send("a@b.com", "Subj", "Body")
        assert len(provider.sent_emails) == 1
        assert provider.sent_emails[0]["recipient"] == "a@b.com"
        assert provider.sent_emails[0]["subject"] == "Subj"

    async def test_multiple_sends_all_logged(self):
        provider = MockEmailProvider()
        await provider.send("a@b.com", "S1", "B1")
        await provider.send("c@d.com", "S2", "B2")
        assert len(provider.sent_emails) == 2

    async def test_sent_emails_empty_on_new_instance(self):
        assert MockEmailProvider().sent_emails == []

    async def test_inherits_base_provider(self):
        assert isinstance(MockEmailProvider(), BaseEmailProvider)


# ═══════════════════════════════════════════════════════════════════════════════
# GmailProvider (stub)
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestGmailProvider:
    def _provider(self) -> GmailProvider:
        return GmailProvider(user="u@gmail.com", app_password="pass")

    def test_provider_name_is_gmail(self):
        assert self._provider().provider_name == "gmail"

    async def test_send_raises_not_implemented(self):
        with pytest.raises(NotImplementedError):
            await self._provider().send(RECIPIENT, SUBJECT, BODY)

    def test_inherits_base_provider(self):
        assert isinstance(self._provider(), BaseEmailProvider)


# ═══════════════════════════════════════════════════════════════════════════════
# SendGridProvider (stub)
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestSendGridProvider:
    def _provider(self) -> SendGridProvider:
        return SendGridProvider(api_key="sg-key", from_email="noreply@example.com")

    def test_provider_name_is_sendgrid(self):
        assert self._provider().provider_name == "sendgrid"

    async def test_send_raises_not_implemented(self):
        with pytest.raises(NotImplementedError):
            await self._provider().send(RECIPIENT, SUBJECT, BODY)

    def test_inherits_base_provider(self):
        assert isinstance(self._provider(), BaseEmailProvider)


# ═══════════════════════════════════════════════════════════════════════════════
# EmailService.from_settings — provider selection
# ═══════════════════════════════════════════════════════════════════════════════

class TestEmailServiceFromSettings:
    def test_mock_provider_selected(self):
        svc = EmailService.from_settings(_mock_settings(EMAIL_PROVIDER="mock"))
        assert svc.provider_name == "mock"
        assert isinstance(svc._provider, MockEmailProvider)

    def test_gmail_provider_selected(self):
        svc = EmailService.from_settings(_mock_settings(EMAIL_PROVIDER="gmail"))
        assert svc.provider_name == "gmail"
        assert isinstance(svc._provider, GmailProvider)

    def test_sendgrid_provider_selected(self):
        svc = EmailService.from_settings(_mock_settings(EMAIL_PROVIDER="sendgrid"))
        assert svc.provider_name == "sendgrid"
        assert isinstance(svc._provider, SendGridProvider)

    def test_case_insensitive_provider_name(self):
        svc = EmailService.from_settings(_mock_settings(EMAIL_PROVIDER="MOCK"))
        assert svc.provider_name == "mock"

    def test_unknown_provider_raises_value_error(self):
        with pytest.raises(ValueError, match="Unknown EMAIL_PROVIDER"):
            EmailService.from_settings(_mock_settings(EMAIL_PROVIDER="carrier_pigeon"))

    def test_empty_provider_defaults_to_mock(self):
        svc = EmailService.from_settings(_mock_settings(EMAIL_PROVIDER=""))
        assert svc.provider_name == "mock"

    def test_none_provider_defaults_to_mock(self):
        settings = _mock_settings()
        settings.EMAIL_PROVIDER = None  # type: ignore[assignment]
        svc = EmailService.from_settings(settings)
        assert svc.provider_name == "mock"

    def test_direct_constructor(self):
        svc = EmailService(provider=MockEmailProvider())
        assert svc.provider_name == "mock"


# ═══════════════════════════════════════════════════════════════════════════════
# EmailService.send_email — guard-rails
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestEmailServiceGuardRails:
    def _svc(self) -> EmailService:
        return EmailService(provider=MockEmailProvider())

    async def test_unapproved_draft_raises(self):
        draft = _approved_draft(approved=False)
        with pytest.raises(DraftNotApprovedError):
            await self._svc().send_email(RECIPIENT, SUBJECT, BODY, draft)

    async def test_already_sent_draft_raises(self):
        draft = _approved_draft(approved=True, sent=True)
        with pytest.raises(DraftAlreadySentError):
            await self._svc().send_email(RECIPIENT, SUBJECT, BODY, draft)

    async def test_unapproved_takes_priority_over_sent(self):
        """If both flags are wrong, DraftNotApprovedError fires first."""
        draft = _approved_draft(approved=False, sent=True)
        with pytest.raises(DraftNotApprovedError):
            await self._svc().send_email(RECIPIENT, SUBJECT, BODY, draft)

    async def test_draft_not_approved_error_is_email_service_error(self):
        assert issubclass(DraftNotApprovedError, EmailServiceError)

    async def test_draft_already_sent_error_is_email_service_error(self):
        assert issubclass(DraftAlreadySentError, EmailServiceError)

    async def test_empty_recipient_raises_value_error(self):
        draft = _approved_draft()
        with pytest.raises(ValueError, match="recipient"):
            await self._svc().send_email("", SUBJECT, BODY, draft)

    async def test_empty_subject_raises_value_error(self):
        draft = _approved_draft()
        with pytest.raises(ValueError, match="subject"):
            await self._svc().send_email(RECIPIENT, "", BODY, draft)

    async def test_empty_body_raises_value_error(self):
        draft = _approved_draft()
        with pytest.raises(ValueError, match="body"):
            await self._svc().send_email(RECIPIENT, SUBJECT, "", draft)

    async def test_none_recipient_raises_value_error(self):
        draft = _approved_draft()
        with pytest.raises(ValueError):
            await self._svc().send_email(None, SUBJECT, BODY, draft)  # type: ignore[arg-type]

    async def test_provider_not_called_on_unapproved(self):
        """Provider.send must never be reached for unapproved drafts."""
        mock_provider = AsyncMock(spec=MockEmailProvider)
        mock_provider.provider_name = "mock"
        svc = EmailService(provider=mock_provider)
        draft = _approved_draft(approved=False)

        with pytest.raises(DraftNotApprovedError):
            await svc.send_email(RECIPIENT, SUBJECT, BODY, draft)

        mock_provider.send.assert_not_called()

    async def test_provider_not_called_on_already_sent(self):
        """Provider.send must never be reached for already-sent drafts."""
        mock_provider = AsyncMock(spec=MockEmailProvider)
        mock_provider.provider_name = "mock"
        svc = EmailService(provider=mock_provider)
        draft = _approved_draft(approved=True, sent=True)

        with pytest.raises(DraftAlreadySentError):
            await svc.send_email(RECIPIENT, SUBJECT, BODY, draft)

        mock_provider.send.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════════
# EmailService.send_email — successful sends
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestEmailServiceSuccessfulSend:
    def _svc(self) -> tuple[EmailService, MockEmailProvider]:
        provider = MockEmailProvider()
        return EmailService(provider=provider), provider

    async def test_returns_send_result(self):
        svc, _ = self._svc()
        draft = _approved_draft()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, draft)
        assert isinstance(result, SendResult)

    async def test_success_true(self):
        svc, _ = self._svc()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert result.success is True

    async def test_provider_name_in_result(self):
        svc, _ = self._svc()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert result.provider == "mock"

    async def test_message_id_non_empty(self):
        svc, _ = self._svc()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert result.message_id

    async def test_sent_at_is_datetime(self):
        svc, _ = self._svc()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert isinstance(result.sent_at, datetime)

    async def test_sent_at_is_utc(self):
        svc, _ = self._svc()
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert result.sent_at.tzinfo is not None

    async def test_to_dict_shape(self):
        svc, _ = self._svc()
        d = (await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())).to_dict()
        assert set(d.keys()) == {"success", "provider", "message_id", "sent_at"}

    async def test_recipient_forwarded_to_provider(self):
        svc, provider = self._svc()
        await svc.send_email("specific@lead.com", SUBJECT, BODY, _approved_draft())
        assert provider.sent_emails[0]["recipient"] == "specific@lead.com"

    async def test_subject_forwarded_to_provider(self):
        svc, provider = self._svc()
        await svc.send_email(RECIPIENT, "Custom Subject", BODY, _approved_draft())
        assert provider.sent_emails[0]["subject"] == "Custom Subject"

    async def test_body_forwarded_to_provider(self):
        svc, provider = self._svc()
        await svc.send_email(RECIPIENT, SUBJECT, "Custom Body", _approved_draft())
        assert provider.sent_emails[0]["body"] == "Custom Body"

    async def test_draft_not_mutated_by_service(self):
        """Service must NOT modify draft.sent — that is the caller's job."""
        svc, _ = self._svc()
        draft = _approved_draft()
        await svc.send_email(RECIPIENT, SUBJECT, BODY, draft)
        # draft.sent should still be False — caller mutates it after the call
        assert draft.sent is False

    async def test_multiple_sends_each_have_unique_message_ids(self):
        svc, _ = self._svc()
        results = [
            await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
            for _ in range(5)
        ]
        ids = [r.message_id for r in results]
        assert len(set(ids)) == 5


# ═══════════════════════════════════════════════════════════════════════════════
# Provider error propagation
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestProviderErrorPropagation:
    async def test_provider_error_propagates(self):
        failing = AsyncMock(spec=BaseEmailProvider)
        failing.provider_name = "mock"
        failing.send = AsyncMock(side_effect=ProviderError("SMTP timeout"))
        svc = EmailService(provider=failing)

        with pytest.raises(ProviderError, match="SMTP timeout"):
            await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())

    async def test_provider_runtime_error_propagates(self):
        failing = AsyncMock(spec=BaseEmailProvider)
        failing.provider_name = "mock"
        failing.send = AsyncMock(side_effect=RuntimeError("connection refused"))
        svc = EmailService(provider=failing)

        with pytest.raises(RuntimeError):
            await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())

    async def test_provider_error_is_email_service_error(self):
        assert issubclass(ProviderError, EmailServiceError)


# ═══════════════════════════════════════════════════════════════════════════════
# Custom provider — extensibility
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
class TestCustomProvider:
    async def test_custom_provider_can_be_plugged_in(self):
        """Any class implementing BaseEmailProvider should work with EmailService."""

        class CustomProvider(BaseEmailProvider):
            @property
            def provider_name(self) -> str:
                return "custom"

            async def send(self, recipient, subject, body) -> SendResult:
                return SendResult(
                    success=True,
                    provider="custom",
                    message_id="custom-001",
                    sent_at=datetime.now(timezone.utc),
                )

        svc = EmailService(provider=CustomProvider())
        result = await svc.send_email(RECIPIENT, SUBJECT, BODY, _approved_draft())
        assert result.provider == "custom"
        assert result.message_id == "custom-001"

    def test_abstract_base_cannot_be_instantiated(self):
        with pytest.raises(TypeError):
            BaseEmailProvider()  # type: ignore[abstract]
