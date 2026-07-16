"""
Security utilities: JWT creation/verification and bcrypt password hashing.

Uses the ``bcrypt`` library directly instead of passlib for Python 3.14
and bcrypt 5.x compatibility (passlib 1.7.4 is incompatible with bcrypt 5.x).
"""
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt

from app.config import settings


# ── Password hashing ──────────────────────────────────────────────────────────

def get_password_hash(password: str) -> str:
    """Return bcrypt hash of *password*."""
    # bcrypt requires bytes; encode to UTF-8 first.
    # Passwords longer than 72 bytes are truncated by bcrypt — that's fine for our use.
    password_bytes = password.encode("utf-8")
    # Truncate at 72 bytes to make the behaviour explicit and avoid ValueError in bcrypt 5.x
    if len(password_bytes) > 72:
        password_bytes = password_bytes[:72]
    hashed = bcrypt.hashpw(password_bytes, bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Return True if *plain_password* matches *hashed_password*."""
    plain_bytes = plain_password.encode("utf-8")
    if len(plain_bytes) > 72:
        plain_bytes = plain_bytes[:72]
    try:
        return bcrypt.checkpw(plain_bytes, hashed_password.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return False


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(
    subject: str | Any,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Create a signed JWT.

    Args:
        subject: Typically the user's email address or ID.
        expires_delta: Custom TTL; defaults to ACCESS_TOKEN_EXPIRE_MINUTES.

    Returns:
        Encoded JWT string.
    """
    expire = datetime.now(timezone.utc) + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": str(subject), "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> str | None:
    """
    Decode and verify a JWT.

    Returns:
        The ``sub`` claim on success, or ``None`` if the token is invalid/expired.
    """
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        return payload.get("sub")
    except JWTError:
        return None


# ── Class-based wrapper (used by auth.py via `SecurityUtils.create_access_token`) ──

class SecurityUtils:
    """
    Convenience class wrapper around the module-level JWT helpers.

    Provides a class-method interface so callers can do:
        SecurityUtils.create_access_token(subject=str(user.id))
    """

    @staticmethod
    def create_access_token(subject: str, **kwargs) -> str:
        """Create a signed JWT for *subject*. See :func:`create_access_token`."""
        return create_access_token(subject=subject, **kwargs)

    @staticmethod
    def verify_password(plain: str, hashed: str) -> bool:
        """Verify *plain* against *hashed*. See :func:`verify_password`."""
        return verify_password(plain, hashed)

    @staticmethod
    def get_password_hash(password: str) -> str:
        """Hash *password*. See :func:`get_password_hash`."""
        return get_password_hash(password)
