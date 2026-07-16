"""
Authentication Service
----------------------
Encapsulates all user-related database operations so route handlers stay thin.

Responsibilities:
  - Look up users by email.
  - Create new users (hashes the plain-text password before persisting).
  - Authenticate a user (verify password against stored hash).
  - Update user profile fields (email, display name, password, active flag).

Design:
  - Stateful service — holds a reference to an open SQLAlchemy Session.
  - Never calls db.commit(); the caller (route handler) controls the
    transaction boundary.
  - All password hashing/verification delegated to SecurityUtils so there
    is a single canonical implementation.

Usage::

    auth_service = AuthService(db)
    user = auth_service.create_user(user_in)
    db.commit()
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.orm import Session

from app.core.security import get_password_hash, verify_password
from app.models.user import User
from app.schemas.user import UserCreate, UserUpdate

logger = logging.getLogger(__name__)


# ── Service ───────────────────────────────────────────────────────────────────

class AuthService:
    """
    Stateful authentication service bound to a single SQLAlchemy session.

    Args:
        db: An open SQLAlchemy Session.  The caller is responsible for
            committing or rolling back.

    Example::

        svc = AuthService(db)
        user = svc.create_user(user_in)
        db.commit()
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_user_by_email(self, email: str) -> Optional[User]:
        """
        Return the User with *email*, or ``None`` if not found.

        The lookup is case-insensitive to avoid duplicate accounts caused by
        different capitalisation.

        Args:
            email: Email address to search for.

        Returns:
            :class:`~app.models.user.User` or ``None``.
        """
        return (
            self._db.query(User)
            .filter(User.email == email.strip().lower())
            .first()
        )

    def get_user_by_id(self, user_id) -> Optional[User]:
        """Return the User with *user_id*, or ``None``."""
        return self._db.query(User).filter(User.id == user_id).first()

    # ── Mutations ─────────────────────────────────────────────────────────────

    def create_user(self, user_in: UserCreate) -> User:
        """
        Persist a new User from *user_in*.

        The plain-text ``password`` is hashed with bcrypt before storage.
        The row is flushed (auto-assigned UUID visible) but not committed.

        Args:
            user_in: :class:`~app.schemas.user.UserCreate` with ``email``,
                     ``full_name`` (optional), and ``password``.

        Returns:
            The newly created :class:`~app.models.user.User`.

        Raises:
            sqlalchemy.exc.IntegrityError: If the email is already taken
                (unique-constraint violation). Callers should check
                ``get_user_by_email`` before calling this.
        """
        # UserCreate uses 'full_name'; User model stores it as 'name'
        display_name: str = (user_in.full_name or "").strip() or user_in.email.split("@")[0]

        user = User(
            email=user_in.email.strip().lower(),
            name=display_name,
            password_hash=get_password_hash(user_in.password),
            is_active=True,
        )
        self._db.add(user)
        self._db.flush()

        logger.info("User created: id=%s email=%r", user.id, user.email)
        return user

    def authenticate_user(self, email: str, password: str) -> Optional[User]:
        """
        Verify *email* + *password* and return the User on success.

        Returns ``None`` if the email is not found OR the password is wrong —
        callers must NOT distinguish between the two failure modes to prevent
        user enumeration.

        Args:
            email:    Candidate email address.
            password: Plain-text password supplied by the user.

        Returns:
            :class:`~app.models.user.User` on success, ``None`` on failure.
        """
        user = self.get_user_by_email(email)
        if user is None:
            # Run hash anyway to keep timing consistent (prevent timing attacks)
            verify_password(password, "$2b$12$notarealhashjustpadding00000000000000000")
            return None

        if not verify_password(password, user.password_hash):
            return None

        return user

    def update_user(self, user: User, user_in: UserUpdate) -> User:
        """
        Apply *user_in* updates to *user* and flush.

        Only fields explicitly set in *user_in* are written so a partial
        update (e.g. change only the display name) does not wipe other fields.

        Args:
            user:    Existing :class:`~app.models.user.User` ORM instance.
            user_in: :class:`~app.schemas.user.UserUpdate` with optional fields.

        Returns:
            The updated :class:`~app.models.user.User`.
        """
        updates = user_in.model_dump(exclude_unset=True)

        if "email" in updates and updates["email"]:
            user.email = updates["email"].strip().lower()

        if "full_name" in updates and updates["full_name"] is not None:
            user.name = updates["full_name"].strip()

        if "password" in updates and updates["password"]:
            user.password_hash = get_password_hash(updates["password"])

        if "is_active" in updates and updates["is_active"] is not None:
            user.is_active = updates["is_active"]

        self._db.flush()
        logger.info("User updated: id=%s fields=%s", user.id, list(updates.keys()))
        return user
