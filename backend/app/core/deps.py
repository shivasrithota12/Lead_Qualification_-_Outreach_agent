"""
FastAPI dependency callables.

Inject these into route handlers via Depends():

    from app.core.deps import get_db, get_current_user

    @router.get("/leads")
    def list_leads(db: Session = Depends(get_db), user = Depends(get_current_user)):
        ...
"""
import uuid
from typing import Generator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import SessionLocal

# ── Database session ──────────────────────────────────────────────────────────

def get_db() -> Generator[Session, None, None]:
    """
    Yield a SQLAlchemy session and guarantee it is closed after the request,
    even when an exception occurs.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Bearer token scheme ───────────────────────────────────────────────────────

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
):
    """
    Validate the Bearer JWT and return the authenticated User row.

    The JWT ``sub`` claim is expected to be the user's UUID (as a string),
    which is what ``create_access_token(subject=str(user.id))`` produces.

    Raises:
        HTTP 401 — token missing, invalid, or expired.
        HTTP 400 — account is inactive.
    """
    _unauth = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise _unauth

    user_id_str: str | None = decode_access_token(credentials.credentials)
    if user_id_str is None:
        raise _unauth

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        raise _unauth

    # Lazy import prevents circular dependency at module load time.
    from app.models.user import User  # noqa: PLC0415

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise _unauth

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account is inactive.",
        )

    return user
