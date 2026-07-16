"""
Unit tests for the POST /api/leads/import (CSV upload) endpoint.

Strategy
--------
• SQLite in-memory for real ORM/FK behaviour.
• FastAPI TestClient with dependency overrides for get_db and get_current_user.
• Tests valid imports, edge cases, error paths, and audit log creation.
• No external network or filesystem I/O.

Run from backend/:
    pytest tests/test_csv_import.py -v
"""
from __future__ import annotations

import io
import uuid
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.deps import get_current_user, get_db
from app.database.base import Base
from app.models.audit_log import AuditLog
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
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _make_user(db: Session) -> User:
    user = User(
        name="CSV Importer",
        email=f"csv_{uuid.uuid4().hex[:8]}@example.com",
        password_hash="$2b$12$fakehashfortest",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _csv_bytes(content: str) -> bytes:
    """Return UTF-8 bytes from a CSV string."""
    return content.encode("utf-8")


def _upload(tc: TestClient, csv_content: str, filename: str = "leads.csv"):
    """Helper to POST a CSV upload."""
    return tc.post(
        "/api/leads/import",
        files={"file": (filename, io.BytesIO(_csv_bytes(csv_content)), "text/csv")},
    )


def _make_client(db: Session):
    """Build a TestClient with DB + user overrides."""
    user = _make_user(db)

    def override_db():
        yield db

    def override_user():
        return user

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return TestClient(app), user


# ═══════════════════════════════════════════════════════════════════════════════
# Happy-path tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCSVImportHappyPath:
    def test_imports_all_valid_rows(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = (
                "name,email,company,job_title,industry,company_size,phone\n"
                "Alice,alice@acme.com,Acme,CTO,SaaS,201-500,+1234567890\n"
                "Bob,bob@corp.com,Corp,VP Sales,FinTech,51-200,\n"
            )
            response = _upload(tc, csv_content)
            assert response.status_code == 200
            data = response.json()
            assert data["imported"] == 2
            assert data["errors"] == []
        finally:
            app.dependency_overrides.clear()

    def test_created_leads_have_correct_fields(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = (
                "name,email,company,job_title,industry,company_size\n"
                "Charlie,charlie@startup.io,Startup,Director,HealthTech,11-50\n"
            )
            _upload(tc, csv_content)

            lead = (
                db.query(Lead)
                .filter(Lead.owner_id == user.id, Lead.name == "Charlie")
                .first()
            )
            assert lead is not None
            assert lead.email == "charlie@startup.io"
            assert lead.company == "Startup"
            assert lead.job_title == "Director"
            assert lead.industry == "HealthTech"
            assert lead.company_size == "11-50"
            assert lead.status == "new"
        finally:
            app.dependency_overrides.clear()

    def test_lead_owner_is_current_user(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = "name,email\nDiana,diana@test.com\n"
            _upload(tc, csv_content)

            lead = (
                db.query(Lead)
                .filter(Lead.owner_id == user.id, Lead.name == "Diana")
                .first()
            )
            assert lead is not None
            assert lead.owner_id == user.id
        finally:
            app.dependency_overrides.clear()

    def test_only_name_column_required(self, db: Session):
        tc, user = _make_client(db)
        try:
            # CSV with only the name column (all other columns missing)
            csv_content = "name\nEve\n"
            response = _upload(tc, csv_content)
            assert response.status_code == 200
            data = response.json()
            assert data["imported"] == 1
        finally:
            app.dependency_overrides.clear()

    def test_audit_log_created_for_each_lead(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = "name,email\nFrank,frank@test.com\nGrace,grace@test.com\n"
            _upload(tc, csv_content)

            # Find audit logs for the newly created leads
            logs = (
                db.query(AuditLog)
                .join(Lead, AuditLog.lead_id == Lead.id)
                .filter(Lead.owner_id == user.id, AuditLog.action == "lead_created")
                .all()
            )
            assert len(logs) >= 2
        finally:
            app.dependency_overrides.clear()

    def test_import_with_extra_columns_ignored(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = (
                "name,email,random_extra_col,another_col\n"
                "Henry,henry@test.com,ignored_value,also_ignored\n"
            )
            response = _upload(tc, csv_content)
            assert response.status_code == 200
            data = response.json()
            assert data["imported"] == 1
        finally:
            app.dependency_overrides.clear()

    def test_bom_prefixed_csv(self, db: Session):
        """CSV files saved by Excel often have a UTF-8 BOM — must be handled."""
        tc, user = _make_client(db)
        try:
            csv_content = "\ufeffname,email\nIvana,ivana@test.com\n"
            response = _upload(tc, csv_content)
            assert response.status_code == 200
            data = response.json()
            assert data["imported"] == 1
        finally:
            app.dependency_overrides.clear()

    def test_whitespace_trimmed_from_fields(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = "name,email\n  Jack  ,  jack@test.com  \n"
            _upload(tc, csv_content)

            lead = (
                db.query(Lead)
                .filter(Lead.owner_id == user.id, Lead.name == "Jack")
                .first()
            )
            assert lead is not None
            assert lead.name == "Jack"
        finally:
            app.dependency_overrides.clear()


# ═══════════════════════════════════════════════════════════════════════════════
# Partial-error tests (some rows bad, some good)
# ═══════════════════════════════════════════════════════════════════════════════

class TestCSVImportPartialErrors:
    def test_skips_rows_with_missing_name(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = (
                "name,email\n"
                "Valid Lead,valid@test.com\n"
                ",no_name@test.com\n"       # missing name
                "Another Valid,av@test.com\n"
            )
            response = _upload(tc, csv_content)
            data = response.json()

            assert response.status_code == 200
            assert data["imported"] == 2
            assert len(data["errors"]) == 1
            assert "name is required" in data["errors"][0].lower()
        finally:
            app.dependency_overrides.clear()

    def test_error_message_contains_row_number(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = (
                "name,email\n"        # row 1 = header
                ",missing@test.com\n" # row 2 — should report "row 2"
            )
            response = _upload(tc, csv_content)
            data = response.json()

            assert len(data["errors"]) == 1
            assert "row 2" in data["errors"][0]
        finally:
            app.dependency_overrides.clear()

    def test_all_bad_rows_returns_zero_imported(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = "name,email\n,no_name_1@test.com\n,no_name_2@test.com\n"
            response = _upload(tc, csv_content)
            data = response.json()

            assert data["imported"] == 0
            assert len(data["errors"]) == 2
        finally:
            app.dependency_overrides.clear()


# ═══════════════════════════════════════════════════════════════════════════════
# Validation / error-path tests
# ═══════════════════════════════════════════════════════════════════════════════

class TestCSVImportValidation:
    def test_rejects_non_csv_extension(self, db: Session):
        tc, user = _make_client(db)
        try:
            csv_content = "name,email\nTest,test@test.com\n"
            response = tc.post(
                "/api/leads/import",
                files={"file": ("leads.txt", io.BytesIO(_csv_bytes(csv_content)), "text/plain")},
            )
            assert response.status_code == 422
            assert "csv" in response.json()["detail"].lower()
        finally:
            app.dependency_overrides.clear()

    def test_rejects_empty_csv(self, db: Session):
        tc, user = _make_client(db)
        try:
            # Only a header row, no data
            csv_content = "name,email\n"
            response = _upload(tc, csv_content)
            assert response.status_code == 422
        finally:
            app.dependency_overrides.clear()

    def test_rejects_csv_exceeding_row_limit(self, db: Session):
        tc, user = _make_client(db)
        try:
            rows = ["name,email"] + [f"Lead {i},lead{i}@test.com" for i in range(1001)]
            csv_content = "\n".join(rows)
            response = _upload(tc, csv_content)
            assert response.status_code == 422
            assert "1000" in response.json()["detail"]
        finally:
            app.dependency_overrides.clear()

    def test_requires_authentication(self):
        """Calling without auth override should return 401/403."""
        csv_content = "name,email\nTest,test@test.com\n"
        with TestClient(app) as tc:
            response = tc.post(
                "/api/leads/import",
                files={"file": ("leads.csv", io.BytesIO(_csv_bytes(csv_content)), "text/csv")},
            )
        assert response.status_code in (401, 403)
