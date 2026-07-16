"""
Pydantic schemas for User-related request/response payloads.

Model field reference (User ORM model):
    id (UUID), name (str), email (str), password_hash (str),
    is_active (bool), created_at (datetime)

Note: the User model does NOT have ``is_superuser`` or ``updated_at``.
      ``full_name`` in request schemas maps to the model's ``name`` field
      via AuthService (the service layer handles the translation).
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------------------------------------------------------------------------
# Base / shared
# ---------------------------------------------------------------------------

class UserBase(BaseModel):
    """Fields shared across user request/response schemas."""

    email: EmailStr = Field(..., description="User's email address")
    full_name: str | None = Field(None, max_length=255, description="Display name")


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class UserCreate(UserBase):
    """Payload required to register a new user."""

    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Plain-text password (will be hashed before storage)",
    )


class UserUpdate(BaseModel):
    """All fields optional — send only what you want to change."""

    email: EmailStr | None = Field(None, description="New email address")
    full_name: str | None = Field(None, max_length=255)
    password: str | None = Field(None, min_length=8, max_length=128)
    is_active: bool | None = None


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class UserInDB(BaseModel):
    """
    User data returned from the API — never includes the password hash.

    Reads directly from the ORM model via ``model_validate(user_instance)``.
    Field ``name`` on the model is exposed as ``name`` here; callers that
    previously used ``full_name`` should use ``name`` instead.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    is_active: bool
    created_at: datetime


# Alias — auth.py returns UserResponse for the /me endpoints
UserResponse = UserInDB


# ---------------------------------------------------------------------------
# Token schemas (kept here for backwards-compatibility imports)
# ---------------------------------------------------------------------------

class TokenData(BaseModel):
    """Decoded claims from a JWT token."""

    email: str | None = None
    user_id: uuid.UUID | None = None
