"""
Comprehensive tests for the Email Draft approval workflow API.

Strategy
────────
• SQLite in-memory for real ORM/FK behaviour.
• FastAPI TestClient with dependency overrides for get_db and get_current_user.
• EmailService is patched at the module level so no real emails are sent.
• Each test wraps its DB ops in a rolled-back transaction for hermeticity.

Run from backend/:
    pytest tests/test_email_drafts_api.py -v
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.database.base import Base
from app.models.audit_log import AuditLog
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.models.user import User
from app.services.email_service import SendResult


# ═══════════════════════════════════════════════════════════════════════════════
# Database fixtures
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(eng, "connect")
    def set_fk(dbapi_conn, _):
        dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)


@pytest.fixture()
def db(engine) -> Generator[Session, None, None]:
    """Hermetic: each test rolls back after completion."""
    conn = engine.connect()
    tx   = conn.begin()
    sess = Session(bind=conn)
    yield sess
    sess.close()
    tx.rollback()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# FastAPI app + TestClient
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def client(db: Session):
    """
    TestClient with:
    - get_db overridden to use the test session
    - get_current_user overridden to return the seeded user
    """
    from app.main import app
    from app.core.deps import get_db, get_current_user

    # We need a user available before the client is built
    user = _seed_user(db)

    def _override_db():
        yield db

    def _override_user():
        return user

    app.dependency_overrides[get_db]           = _override_db
    app.dependency_overrides[get_current_user] = _override_user

    with TestClient(app) as c:
        yield c, db, user

    app.dependency_overrides.clear()


# ═══════════════════════════════════════════════════════════════════════════════
# Seed helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _seed_user(db: Session) -> User:
    user = User(
        id=uuid.uuid4(),
        name="Test Owner",
        email=f"owner_{uuid.uuid4().hex[:6]}@test.com",
        password_hash="hashed",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _seed_lead(db: Session, user: User, email: str | None = "lead@acme.com") -> Lead:
    lead = Lead(
        id=uuid.uuid4(),
        owner_id=user.id,
        name="Acme Contact",
        email=email,
        company="Acme Corp",
        job_title="CTO",
        industry="SaaS",
        status="qualified",
    )
    db.add(lead)
    db.flush()
    return lead


def _seed_draft(
    db: Session,
    lead: Lead,
    user: User,
    approved: bool = False,
    sent: bool = False,
) -> EmailDraft:
    draft = EmailDraft(
        id=uuid.uuid4(),
        lead_id=lead.id,
        owner_id=user.id,
        subject="Quick question",
        body="Hi there, reaching out...",
        approved=approved,
        sent=sent,
        edited=False,
    )
    db.add(draft)
    db.flush()
    return draft


def _mock_send_result() -> SendResult:
    return SendResult(
        success=True,
        provider="mock",
        message_id=f"mock-{uuid.uuid4().hex}",
        sent_at=datetime.now(timezone.utc),
    )


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/email-drafts
# ═══════════════════════════════════════════════════════════════════════════════

class TestListDrafts:
    def test_returns_200(self, client):
        c, db, user = client
        resp = c.get("/api/email-drafts")
        assert resp.status_code == 200

    def test_empty_list(self, client):
        c, db, user = client
        data = c.get("/api/email-drafts").json()
        assert data["total"] == 0
        assert data["items"] == []

    def test_returns_own_drafts(self, client):
        c, db, user = client
        lead = _seed_lead(db, user)
        _seed_draft(db, lead, user)
        data = c.get("/api/email-drafts").json()
        assert data["total"] == 1

    def test_filter_pending(self, client):
        c, db, user = client
        lead = _seed_lead(db, user)
        _seed_draft(db, lead, user, approved=False, sent=False)
        _seed_draft(db, lead, user, approved=True,  sent=True)
        data = c.get("/api/email-drafts?filter=pending").json()
        assert data["total"] == 1

    def test_filter_sent(self, client):
        c, db, user = client
        lead = _seed_lead(db, user)
        _seed_draft(db, lead, user, approved=True, sent=True)
        _seed_draft(db, lead, user, approved=False, sent=False)
        data = c.get("/api/email-drafts?filter=sent").json()
        assert data["total"] == 1

    def test_pagination_skip_limit(self, client):
        c, db, user = client
        lead = _seed_lead(db, user)
        for _ in range(5):
            _seed_draft(db, lead, user)
        data = c.get("/api/email-drafts?skip=2&limit=2").json()
        assert len(data["items"]) == 2
        assert data["total"] == 5

    def test_response_shape(self, client):
        c, db, user = client
        lead = _seed_lead(db, user)
        _seed_draft(db, lead, user)
        item = c.get("/api/email-drafts").json()["items"][0]
        required = {"id", "lead_id", "owner_id", "subject", "body",
                    "approved", "sent", "edited", "created_at", "sent_at"}
        assert required.issubset(set(item.keys()))


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/email-drafts/{draft_id}
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetDraft:
    def test_returns_200(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        resp  = c.get(f"/api/email-drafts/{draft.id}")
        assert resp.status_code == 200

    def test_404_on_wrong_owner(self, client, engine):
        c, db, user = client
        with Session(bind=engine) as s2:
            other_user = _seed_user(s2)
            other_lead = _seed_lead(s2, other_user)
            other_draft = _seed_draft(s2, other_lead, other_user)
            s2.commit()
            draft_id = other_draft.id

        resp = c.get(f"/api/email-drafts/{draft_id}")
        assert resp.status_code == 404

    def test_contains_lead_info(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        data  = c.get(f"/api/email-drafts/{draft.id}").json()
        assert data["lead"]["company"] == "Acme Corp"

    def test_contains_audit_logs_key(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        data  = c.get(f"/api/email-drafts/{draft.id}").json()
        assert "audit_logs" in data


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/edit
# ═══════════════════════════════════════════════════════════════════════════════

class TestEditDraft:
    def test_returns_200(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        resp  = c.put(
            f"/api/email-drafts/{draft.id}/edit",
            json={"subject": "New subject", "body": "New body"},
        )
        assert resp.status_code == 200

    def test_subject_updated(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/edit", json={"subject": "Updated", "body": "Body"})
        db.refresh(draft)
        assert draft.subject == "Updated"

    def test_body_updated(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/edit", json={"subject": "Subj", "body": "New body text"})
        db.refresh(draft)
        assert draft.body == "New body text"

    def test_edited_flag_set_true(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/edit", json={"subject": "S", "body": "B"})
        db.refresh(draft)
        assert draft.edited is True

    def test_audit_log_written(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/edit", json={"subject": "S", "body": "B"})
        log = db.query(AuditLog).filter(
            AuditLog.lead_id == lead.id,
            AuditLog.action == "draft_edited",
        ).first()
        assert log is not None

    def test_cannot_edit_sent_draft(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=True, sent=True)
        resp  = c.put(
            f"/api/email-drafts/{draft.id}/edit",
            json={"subject": "S", "body": "B"},
        )
        assert resp.status_code == 409

    def test_404_on_unknown_draft(self, client):
        c, db, user = client
        resp = c.put(
            f"/api/email-drafts/{uuid.uuid4()}/edit",
            json={"subject": "S", "body": "B"},
        )
        assert resp.status_code == 404

    def test_empty_subject_rejected(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        resp  = c.put(
            f"/api/email-drafts/{draft.id}/edit",
            json={"subject": "", "body": "Body"},
        )
        assert resp.status_code == 422

    def test_edit_preserves_other_fields(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=False)
        c.put(f"/api/email-drafts/{draft.id}/edit", json={"subject": "S", "body": "B"})
        db.refresh(draft)
        assert draft.approved is False   # not changed by edit
        assert draft.sent     is False


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/approve
# ═══════════════════════════════════════════════════════════════════════════════

class TestApproveDraft:
    def _patch_email_service(self, result: SendResult | None = None, raises: Exception | None = None):
        """Context manager that patches EmailService.send_email in the router module."""
        mock_svc = MagicMock()
        if raises:
            mock_svc.send_email = AsyncMock(side_effect=raises)
        else:
            mock_svc.send_email = AsyncMock(return_value=result or _mock_send_result())

        return patch(
            "app.api.email_drafts._build_email_service",
            return_value=mock_svc,
        )

    def test_returns_200_on_success(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            resp = c.put(f"/api/email-drafts/{draft.id}/approve")
        assert resp.status_code == 200

    def test_response_contains_message_id(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        result = _mock_send_result()
        with self._patch_email_service(result=result):
            data = c.put(f"/api/email-drafts/{draft.id}/approve").json()
        assert data["message_id"] == result.message_id

    def test_response_contains_provider(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            data = c.put(f"/api/email-drafts/{draft.id}/approve").json()
        assert data["provider"] == "mock"

    def test_draft_approved_and_sent_after_approve(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            c.put(f"/api/email-drafts/{draft.id}/approve")
        db.refresh(draft)
        assert draft.approved is True
        assert draft.sent     is True

    def test_sent_at_populated(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            c.put(f"/api/email-drafts/{draft.id}/approve")
        db.refresh(draft)
        assert draft.sent_at is not None

    def test_send_called_exactly_once(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        mock_svc = MagicMock()
        mock_svc.send_email = AsyncMock(return_value=_mock_send_result())
        with patch("app.api.email_drafts._build_email_service", return_value=mock_svc):
            c.put(f"/api/email-drafts/{draft.id}/approve")
        mock_svc.send_email.assert_called_once()

    def test_audit_log_email_sent_written(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            c.put(f"/api/email-drafts/{draft.id}/approve")
        log = db.query(AuditLog).filter(
            AuditLog.lead_id == lead.id,
            AuditLog.action == "email_sent",
        ).first()
        assert log is not None

    def test_duplicate_approval_returns_409(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=True, sent=True)
        with self._patch_email_service():
            resp = c.put(f"/api/email-drafts/{draft.id}/approve")
        assert resp.status_code == 409

    def test_already_approved_not_sent_returns_409(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=True, sent=False)
        with self._patch_email_service():
            resp = c.put(f"/api/email-drafts/{draft.id}/approve")
        assert resp.status_code == 409

    def test_lead_without_email_returns_422(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user, email=None)
        draft = _seed_draft(db, lead, user)
        with self._patch_email_service():
            resp = c.put(f"/api/email-drafts/{draft.id}/approve")
        assert resp.status_code == 422

    def test_rollback_on_provider_failure(self, client):
        """If EmailService raises, the draft must NOT be marked sent."""
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        draft_id = draft.id  # capture before any session state changes

        with self._patch_email_service(raises=RuntimeError("SMTP down")):
            resp = c.put(f"/api/email-drafts/{draft_id}/approve")

        assert resp.status_code == 502

        # The request handler rolled back — the session no longer tracks the old
        # draft instance.  Re-fetch directly by ID to check persisted state.
        db.expire_all()
        refreshed = db.get(EmailDraft, draft_id)
        assert refreshed is not None
        assert refreshed.sent     is False
        assert refreshed.approved is False

    def test_no_audit_log_on_provider_failure(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)

        with self._patch_email_service(raises=RuntimeError("SMTP down")):
            c.put(f"/api/email-drafts/{draft.id}/approve")

        log = db.query(AuditLog).filter(
            AuditLog.lead_id == lead.id,
            AuditLog.action  == "email_sent",
        ).first()
        assert log is None

    def test_404_on_unknown_draft(self, client):
        c, db, user = client
        with self._patch_email_service():
            resp = c.put(f"/api/email-drafts/{uuid.uuid4()}/approve")
        assert resp.status_code == 404

    def test_send_called_with_correct_recipient(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user, email="cto@startup.com")
        draft = _seed_draft(db, lead, user)
        mock_svc = MagicMock()
        mock_svc.send_email = AsyncMock(return_value=_mock_send_result())
        with patch("app.api.email_drafts._build_email_service", return_value=mock_svc):
            c.put(f"/api/email-drafts/{draft.id}/approve")
        call_kwargs = mock_svc.send_email.call_args.kwargs
        assert call_kwargs.get("recipient") == "cto@startup.com"


# ═══════════════════════════════════════════════════════════════════════════════
# PUT /api/email-drafts/{draft_id}/reject
# ═══════════════════════════════════════════════════════════════════════════════

class TestRejectDraft:
    def test_returns_200(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        resp  = c.put(f"/api/email-drafts/{draft.id}/reject")
        assert resp.status_code == 200

    def test_approved_stays_false(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=False)
        c.put(f"/api/email-drafts/{draft.id}/reject")
        db.refresh(draft)
        assert draft.approved is False

    def test_sent_stays_false(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/reject")
        db.refresh(draft)
        assert draft.sent is False

    def test_reject_never_sends_email(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        mock_svc = MagicMock()
        mock_svc.send_email = AsyncMock(return_value=_mock_send_result())
        with patch("app.api.email_drafts._build_email_service", return_value=mock_svc):
            c.put(f"/api/email-drafts/{draft.id}/reject")
        mock_svc.send_email.assert_not_called()

    def test_audit_log_draft_rejected_written(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user)
        c.put(f"/api/email-drafts/{draft.id}/reject")
        log = db.query(AuditLog).filter(
            AuditLog.lead_id == lead.id,
            AuditLog.action == "draft_rejected",
        ).first()
        assert log is not None

    def test_cannot_reject_sent_draft(self, client):
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=True, sent=True)
        resp  = c.put(f"/api/email-drafts/{draft.id}/reject")
        assert resp.status_code == 409

    def test_404_on_unknown_draft(self, client):
        c, db, user = client
        resp = c.put(f"/api/email-drafts/{uuid.uuid4()}/reject")
        assert resp.status_code == 404

    def test_can_reject_approved_not_sent_draft(self, client):
        """An approved-but-not-sent draft can still be rejected."""
        c, db, user = client
        lead  = _seed_lead(db, user)
        draft = _seed_draft(db, lead, user, approved=True, sent=False)
        resp  = c.put(f"/api/email-drafts/{draft.id}/reject")
        assert resp.status_code == 200
        db.refresh(draft)
        assert draft.approved is False


# ═══════════════════════════════════════════════════════════════════════════════
# Authorization
# ═══════════════════════════════════════════════════════════════════════════════

class TestUnauthorizedAccess:
    """Verify that a second user cannot act on another user's drafts."""

    def test_other_user_cannot_get_draft(self, db: Session, engine):
        from app.main import app
        from app.core.deps import get_db, get_current_user

        # Seed data for user A
        user_a = _seed_user(db)
        lead_a = _seed_lead(db, user_a)
        draft_a = _seed_draft(db, lead_a, user_a)
        db.flush()

        # user_b is the authenticated caller
        user_b = _seed_user(db)
        db.flush()

        def _override_db():
            yield db

        def _override_user_b():
            return user_b

        app.dependency_overrides[get_db]           = _override_db
        app.dependency_overrides[get_current_user] = _override_user_b

        with TestClient(app) as c:
            resp = c.get(f"/api/email-drafts/{draft_a.id}")

        app.dependency_overrides.clear()
        assert resp.status_code == 404

    def test_other_user_cannot_edit_draft(self, db: Session, engine):
        from app.main import app
        from app.core.deps import get_db, get_current_user

        user_a = _seed_user(db)
        lead_a = _seed_lead(db, user_a)
        draft_a = _seed_draft(db, lead_a, user_a)
        user_b = _seed_user(db)
        db.flush()

        def _override_db():
            yield db

        def _override_user_b():
            return user_b

        app.dependency_overrides[get_db]           = _override_db
        app.dependency_overrides[get_current_user] = _override_user_b

        with TestClient(app) as c:
            resp = c.put(
                f"/api/email-drafts/{draft_a.id}/edit",
                json={"subject": "Hijack", "body": "Hijacked body"},
            )

        app.dependency_overrides.clear()
        assert resp.status_code == 404

    def test_other_user_cannot_approve_draft(self, db: Session, engine):
        from app.main import app
        from app.core.deps import get_db, get_current_user

        user_a = _seed_user(db)
        lead_a = _seed_lead(db, user_a)
        draft_a = _seed_draft(db, lead_a, user_a)
        user_b = _seed_user(db)
        db.flush()

        def _override_db():
            yield db

        def _override_user_b():
            return user_b

        app.dependency_overrides[get_db]           = _override_db
        app.dependency_overrides[get_current_user] = _override_user_b

        with patch("app.api.email_drafts._build_email_service", return_value=MagicMock()):
            with TestClient(app) as c:
                resp = c.put(f"/api/email-drafts/{draft_a.id}/approve")

        app.dependency_overrides.clear()
        assert resp.status_code == 404
