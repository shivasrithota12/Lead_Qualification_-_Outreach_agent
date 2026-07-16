"""
Unit tests for AuthService and SecurityUtils.

Strategy
--------
• SQLite in-memory with the real User ORM model for DB tests.
• No network calls, no real bcrypt rounds skipped — tests use real hashing
  (passlib is fast enough for unit tests).
• Every public method of AuthService is covered.
• SecurityUtils wrapper methods are also verified.

Run from backend/:
    pytest tests/test_auth_service.py -v
"""
from __future__ import annotations

import uuid
from typing import Generator
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import (
    SecurityUtils,
    create_access_token,
    decode_access_token,
    get_password_hash,
    verify_password,
)
from app.database.base import Base
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate
from app.services.auth_service import AuthService


# ═══════════════════════════════════════════════════════════════════════════════
# Database fixtures
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
def engine():
    """SQLite in-memory engine for the entire module."""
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
    """Yield a session that is rolled back after each test."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def svc(db: Session) -> AuthService:
    return AuthService(db)


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _make_user_create(
    email: str = "test@example.com",
    password: str = "securepass123",
    full_name: str | None = "Test User",
) -> UserCreate:
    return UserCreate(email=email, password=password, full_name=full_name)


# ═══════════════════════════════════════════════════════════════════════════════
# AuthService.create_user
# ═══════════════════════════════════════════════════════════════════════════════

class TestCreateUser:
    def test_creates_user_with_correct_fields(self, svc: AuthService, db: Session):
        user_in = _make_user_create(email="create@example.com", full_name="Alice Liddell")
        user = svc.create_user(user_in)

        assert user.id is not None
        assert user.email == "create@example.com"
        assert user.name == "Alice Liddell"
        assert user.is_active is True
        # Password must be stored as a hash, never the plain text
        assert user.password_hash != "securepass123"
        assert user.password_hash.startswith("$2b$")

    def test_email_is_lowercased(self, svc: AuthService, db: Session):
        user_in = _make_user_create(email="UPPER@Example.COM")
        user = svc.create_user(user_in)
        assert user.email == "upper@example.com"

    def test_full_name_none_defaults_to_email_prefix(self, svc: AuthService, db: Session):
        user_in = _make_user_create(
            email="nofullname@example.com", full_name=None
        )
        user = svc.create_user(user_in)
        # Should default to the email username part
        assert user.name == "nofullname"

    def test_user_is_flushed_has_id(self, svc: AuthService, db: Session):
        user_in = _make_user_create(email="flushed@example.com")
        user = svc.create_user(user_in)
        assert isinstance(user.id, uuid.UUID)


# ═══════════════════════════════════════════════════════════════════════════════
# AuthService.get_user_by_email
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetUserByEmail:
    def test_returns_user_when_found(self, svc: AuthService, db: Session):
        user_in = _make_user_create(email="lookup@example.com")
        created = svc.create_user(user_in)
        db.flush()

        found = svc.get_user_by_email("lookup@example.com")
        assert found is not None
        assert found.id == created.id

    def test_returns_none_when_not_found(self, svc: AuthService):
        result = svc.get_user_by_email("nobody@example.com")
        assert result is None

    def test_lookup_is_case_insensitive(self, svc: AuthService, db: Session):
        user_in = _make_user_create(email="citest@example.com")
        svc.create_user(user_in)
        db.flush()

        found = svc.get_user_by_email("CITEST@EXAMPLE.COM")
        assert found is not None


# ═══════════════════════════════════════════════════════════════════════════════
# AuthService.authenticate_user
# ═══════════════════════════════════════════════════════════════════════════════

class TestAuthenticateUser:
    def test_returns_user_on_valid_credentials(self, svc: AuthService, db: Session):
        user_in = _make_user_create(
            email="auth@example.com", password="correct_password99"
        )
        svc.create_user(user_in)
        db.flush()

        user = svc.authenticate_user("auth@example.com", "correct_password99")
        assert user is not None
        assert user.email == "auth@example.com"

    def test_returns_none_on_wrong_password(self, svc: AuthService, db: Session):
        user_in = _make_user_create(
            email="wrongpw@example.com", password="right_password99"
        )
        svc.create_user(user_in)
        db.flush()

        result = svc.authenticate_user("wrongpw@example.com", "wrong_password99")
        assert result is None

    def test_returns_none_on_unknown_email(self, svc: AuthService):
        result = svc.authenticate_user("unknown@example.com", "password")
        assert result is None

    def test_timing_safe_on_unknown_email(self, svc: AuthService):
        """Ensure verify_password is called even when user doesn't exist (timing attack guard)."""
        with patch(
            "app.services.auth_service.verify_password",
            return_value=False,
        ) as mock_verify:
            result = svc.authenticate_user("ghost@example.com", "pw")
        assert result is None
        # verify_password must be called to make the timing consistent
        mock_verify.assert_called_once()


# ═══════════════════════════════════════════════════════════════════════════════
# AuthService.update_user
# ═══════════════════════════════════════════════════════════════════════════════

class TestUpdateUser:
    def _create_and_flush(self, svc: AuthService, db: Session, email: str) -> User:
        user = svc.create_user(_make_user_create(email=email))
        db.flush()
        return user

    def test_updates_display_name(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "upd_name@example.com")
        updated = svc.update_user(user, UserUpdate(full_name="New Name"))
        assert updated.name == "New Name"

    def test_updates_email(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "upd_email@example.com")
        updated = svc.update_user(user, UserUpdate(email="new_email@example.com"))
        assert updated.email == "new_email@example.com"

    def test_updates_password(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "upd_pw@example.com")
        old_hash = user.password_hash
        svc.update_user(user, UserUpdate(password="brandnewpassword99"))
        assert user.password_hash != old_hash
        assert verify_password("brandnewpassword99", user.password_hash)

    def test_updates_is_active(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "upd_active@example.com")
        assert user.is_active is True
        svc.update_user(user, UserUpdate(is_active=False))
        assert user.is_active is False

    def test_partial_update_does_not_wipe_other_fields(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "partial@example.com")
        original_email = user.email
        original_hash = user.password_hash
        # Only update the display name
        svc.update_user(user, UserUpdate(full_name="Only Name Changed"))
        assert user.email == original_email
        assert user.password_hash == original_hash

    def test_none_values_not_applied(self, svc: AuthService, db: Session):
        user = self._create_and_flush(svc, db, "none_vals@example.com")
        original_name = user.name
        # Passing None for full_name should be a no-op
        svc.update_user(user, UserUpdate(full_name=None))
        assert user.name == original_name


# ═══════════════════════════════════════════════════════════════════════════════
# SecurityUtils wrapper
# ═══════════════════════════════════════════════════════════════════════════════

class TestSecurityUtils:
    def test_create_access_token_returns_string(self):
        token = SecurityUtils.create_access_token(subject="test-subject")
        assert isinstance(token, str)
        assert len(token) > 20

    def test_created_token_is_decodable(self):
        token = SecurityUtils.create_access_token(subject="user-uuid-abc123")
        sub = decode_access_token(token)
        assert sub == "user-uuid-abc123"

    def test_verify_password_correct(self):
        hashed = get_password_hash("my_password")
        assert SecurityUtils.verify_password("my_password", hashed) is True

    def test_verify_password_wrong(self):
        hashed = get_password_hash("my_password")
        assert SecurityUtils.verify_password("wrong", hashed) is False

    def test_get_password_hash_produces_bcrypt(self):
        hashed = SecurityUtils.get_password_hash("some_password")
        assert hashed.startswith("$2b$")


# ═══════════════════════════════════════════════════════════════════════════════
# JWT module-level functions
# ═══════════════════════════════════════════════════════════════════════════════

class TestJWTFunctions:
    def test_create_and_decode_roundtrip(self):
        subject = str(uuid.uuid4())
        token = create_access_token(subject=subject)
        decoded = decode_access_token(token)
        assert decoded == subject

    def test_decode_returns_none_for_invalid_token(self):
        result = decode_access_token("this.is.not.a.valid.jwt")
        assert result is None

    def test_decode_returns_none_for_tampered_token(self):
        token = create_access_token(subject="legit")
        tampered = token[:-5] + "XXXXX"
        result = decode_access_token(tampered)
        assert result is None
