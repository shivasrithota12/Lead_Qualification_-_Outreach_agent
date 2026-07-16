"""
JWT token Pydantic schemas.

These are separate from user.py to keep each schema file focused on a single
concern and to avoid circular imports.

Imported in:
    app.api.auth  — login returns Token; register returns TokenWithUser
"""
from pydantic import BaseModel

from app.schemas.user import UserInDB


class Token(BaseModel):
    """JWT access token returned after a successful login."""

    access_token: str
    token_type: str = "bearer"


class TokenWithUser(BaseModel):
    """
    JWT access token + user profile returned after a successful registration.

    Including the user object saves the frontend from a redundant /me call.
    """

    access_token: str
    token_type: str = "bearer"
    user: UserInDB
