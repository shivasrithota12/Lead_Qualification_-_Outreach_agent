"""
Unit tests for the Analytics API.

Strategy
--------
• SQLite in-memory for real ORM/FK behaviour.
• FastAPI TestClient with dependency overrides for get_db and get_current_user.
• Covers GET /api/analytics/summary and GET /api/analytics/pipeline.
• Tests both empty-state responses and responses with seeded data.

Run from backend/:
    pytest tests/test_analytics.py -v
"""
from __future__ import annotations

import uuid
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.deps import get_current_user, get_db
from app.database.base import Base
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.models.user import User
from app.main import app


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
    def enable_fk(dbapi_conn, _):
        dbapi_conn.cursor().execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)


@pytest.fixture(scope="module")
def SessionLocal(engine):
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


@pytest.fixture()
def db(SessionLocal) -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ═══════════════════════════════════════════════════════════════════════════════
# Users and test data helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _make_user(db: Session, email: str = "analytics@example.com") -> User:
    user = User(
        name="Analytics User",
        email=email,
        password_hash="$2b$12$fakehashfortest",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _make_lead(
    db: Session,
    owner_id: uuid.UUID,
    *,
    status: str = "new",
    score: float | None = None,
    classification: str | None = None,
) -> Lead:
    lead = Lead(
        owner_id=owner_id,
        name="Test Lead",
        status=status,
        score=score,
        classification=classification,
    )
    db.add(lead)
    db.flush()
    return lead


def _make_draft(
    db: Session,
    lead_id: uuid.UUID,
    owner_id: uuid.UUID,
    *,
    sent: bool = False,
    approved: bool = False,
) -> EmailDraft:
    draft = EmailDraft(
        lead_id=lead_id,
        owner_id=owner_id,
        subject="Subject",
        body="Body",
        sent=sent,
        approved=approved,
        edited=False,
    )
    db.add(draft)
    db.flush()
    return draft


# ═══════════════════════════════════════════════════════════════════════════════
# FastAPI TestClient with dependency overrides
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def client(db: Session) -> TestClient:
    """
    TestClient that injects the in-memory SQLite session and a mock user.

    The mock user is created fresh for each test (via the `db` fixture which
    rolls back after each test).
    """
    user = _make_user(db, email=f"u_{uuid.uuid4().hex[:8]}@test.com")

    def override_db():
        yield db

    def override_user():
        return user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    yield TestClient(app), user, db
    app.dependency_overrides.clear()


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/summary — empty state
# ═══════════════════════════════════════════════════════════════════════════════

class TestAnalyticsSummaryEmpty:
    def test_returns_200(self, client):
        tc, user, db = client
        response = tc.get("/api/analytics/summary")
        assert response.status_code == 200

    def test_all_counts_zero_when_no_leads(self, client):
        tc, user, db = client
        data = tc.get("/api/analytics/summary").json()

        assert data["total_leads"] == 0
        assert data["qualified_leads"] == 0
        assert data["disqualified_leads"] == 0
        assert data["new_leads"] == 0
        assert data["contacted_leads"] == 0
        assert data["nurture_leads"] == 0
        assert data["total_outreach"] == 0
        assert data["sent_outreach"] == 0
        assert data["draft_outreach"] == 0

    def test_rates_zero_when_no_leads(self, client):
        tc, user, db = client
        data = tc.get("/api/analytics/summary").json()
        assert data["qualification_rate"] == 0.0
        assert data["reply_rate"] == 0.0
        assert data["avg_score"] == 0.0


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/summary — with seeded data
# ═══════════════════════════════════════════════════════════════════════════════

class TestAnalyticsSummaryWithData:
    def test_counts_leads_by_status(self, client):
        tc, user, db = client

        _make_lead(db, user.id, status="new")
        _make_lead(db, user.id, status="new")
        _make_lead(db, user.id, status="qualified")
        _make_lead(db, user.id, status="contacted")
        _make_lead(db, user.id, status="nurture")
        _make_lead(db, user.id, status="archived")

        data = tc.get("/api/analytics/summary").json()

        assert data["total_leads"] == 6
        assert data["new_leads"] == 2
        assert data["qualified_leads"] == 1
        assert data["contacted_leads"] == 1
        assert data["nurture_leads"] == 1
        # archived leads count as disqualified
        assert data["disqualified_leads"] >= 1

    def test_qualification_rate_calculation(self, client):
        tc, user, db = client

        # 2 qualified out of 4 total = 50%
        _make_lead(db, user.id, status="qualified")
        _make_lead(db, user.id, status="qualified")
        _make_lead(db, user.id, status="new")
        _make_lead(db, user.id, status="new")

        data = tc.get("/api/analytics/summary").json()

        assert data["total_leads"] == 4
        assert data["qualified_leads"] == 2
        assert data["qualification_rate"] == 50.0

    def test_avg_score_only_counts_scored_leads(self, client):
        tc, user, db = client

        _make_lead(db, user.id, score=80.0)
        _make_lead(db, user.id, score=60.0)
        _make_lead(db, user.id, score=None)  # unscored — excluded from avg

        data = tc.get("/api/analytics/summary").json()
        assert data["avg_score"] == 70.0

    def test_draft_counts(self, client):
        tc, user, db = client

        lead = _make_lead(db, user.id)
        _make_draft(db, lead.id, user.id, sent=False, approved=False)  # pending
        _make_draft(db, lead.id, user.id, sent=True, approved=True)    # sent
        _make_draft(db, lead.id, user.id, sent=False, approved=True)   # approved but not sent

        data = tc.get("/api/analytics/summary").json()

        assert data["total_outreach"] == 3
        assert data["sent_outreach"] == 1
        assert data["draft_outreach"] == 1  # only sent=False AND approved=False

    def test_disqualified_includes_classification_disqualify(self, client):
        tc, user, db = client

        _make_lead(db, user.id, status="new", classification="disqualify")
        _make_lead(db, user.id, status="archived")

        data = tc.get("/api/analytics/summary").json()
        # Both should be counted — archived status and disqualify classification
        assert data["disqualified_leads"] >= 2

    def test_other_user_leads_not_counted(self, client, SessionLocal):
        tc, user, db = client

        # Create a second user with their own lead in the same DB session
        other_user = _make_user(db, email=f"other_{uuid.uuid4().hex[:6]}@test.com")
        _make_lead(db, other_user.id, status="qualified")

        # Our user has no leads
        data = tc.get("/api/analytics/summary").json()
        assert data["total_leads"] == 0
        assert data["qualified_leads"] == 0


# ═══════════════════════════════════════════════════════════════════════════════
# GET /api/analytics/pipeline
# ═══════════════════════════════════════════════════════════════════════════════

class TestPipelineBreakdown:
    def test_returns_200(self, client):
        tc, user, db = client
        response = tc.get("/api/analytics/pipeline")
        assert response.status_code == 200

    def test_empty_pipeline(self, client):
        tc, user, db = client
        data = tc.get("/api/analytics/pipeline").json()
        assert data["pipeline"] == {}

    def test_counts_grouped_by_status(self, client):
        tc, user, db = client

        _make_lead(db, user.id, status="new")
        _make_lead(db, user.id, status="new")
        _make_lead(db, user.id, status="qualified")
        _make_lead(db, user.id, status="archived")

        data = tc.get("/api/analytics/pipeline").json()

        pipeline = data["pipeline"]
        assert pipeline["new"] == 2
        assert pipeline["qualified"] == 1
        assert pipeline["archived"] == 1

    def test_missing_statuses_not_in_response(self, client):
        tc, user, db = client
        _make_lead(db, user.id, status="new")

        data = tc.get("/api/analytics/pipeline").json()
        pipeline = data["pipeline"]

        # Only "new" should appear — no "qualified" key since there are no qualified leads
        assert "new" in pipeline
        assert "qualified" not in pipeline

    def test_other_user_leads_excluded(self, client):
        tc, user, db = client

        other = _make_user(db, email=f"pip_other_{uuid.uuid4().hex[:6]}@test.com")
        _make_lead(db, other.id, status="qualified")

        data = tc.get("/api/analytics/pipeline").json()
        assert data["pipeline"] == {}


# ═══════════════════════════════════════════════════════════════════════════════
# Auth guard
# ═══════════════════════════════════════════════════════════════════════════════

class TestAnalyticsAuthGuard:
    def test_summary_requires_auth(self):
        """Calling without the dependency override should return 401/403."""
        # Use a fresh client without overrides
        with TestClient(app) as tc:
            response = tc.get("/api/analytics/summary")
        assert response.status_code in (401, 403)

    def test_pipeline_requires_auth(self):
        with TestClient(app) as tc:
            response = tc.get("/api/analytics/pipeline")
        assert response.status_code in (401, 403)
