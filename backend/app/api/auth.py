"""
Authentication API routes.

Handles user registration, login, and profile management.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.schemas.user import (
    UserCreate,
    UserUpdate,
    UserInDB,
    UserResponse,
)
from app.schemas.token import Token, TokenWithUser
from app.services.auth_service import AuthService
from app.core.security import SecurityUtils

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# POST /api/auth/register
# ---------------------------------------------------------------------------

@router.post(
    "/register",
    response_model=TokenWithUser,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description="Creates a new user account and returns an access token alongside the created user.",
)
def register(
    user_in: UserCreate,
    db: Session = Depends(get_db),
) -> TokenWithUser:
    """Register a new user and return a JWT token."""
    auth_service = AuthService(db)

    # Check if the email is already taken
    existing = auth_service.get_user_by_email(user_in.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )

    user = auth_service.create_user(user_in)
    access_token = SecurityUtils.create_access_token(subject=str(user.id))

    return TokenWithUser(
        access_token=access_token,
        token_type="bearer",
        user=UserInDB.model_validate(user),
    )


# ---------------------------------------------------------------------------
# POST /api/auth/login
# ---------------------------------------------------------------------------

@router.post(
    "/login",
    response_model=Token,
    summary="Login and obtain a JWT token",
    description="Accepts OAuth2 username/password form data and returns a JWT access token.",
)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> Token:
    """Authenticate a user and return a JWT access token."""
    auth_service = AuthService(db)

    user = auth_service.authenticate_user(
        email=form_data.username,
        password=form_data.password,
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    access_token = SecurityUtils.create_access_token(subject=str(user.id))

    return Token(access_token=access_token, token_type="bearer")


# ---------------------------------------------------------------------------
# GET /api/auth/me
# ---------------------------------------------------------------------------

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user",
    description="Returns the profile of the currently authenticated user.",
)
def get_me(
    current_user=Depends(get_current_user),
) -> UserResponse:
    """Return the currently authenticated user's profile."""
    return UserResponse.model_validate(current_user)


# ---------------------------------------------------------------------------
# PUT /api/auth/me
# ---------------------------------------------------------------------------

@router.put(
    "/me",
    response_model=UserResponse,
    summary="Update current user profile",
    description="Allows the authenticated user to update their name, email, or password.",
)
def update_me(
    user_in: UserUpdate,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Update the currently authenticated user's profile."""
    auth_service = AuthService(db)

    # If the user wants to change their email, make sure it is not taken
    if user_in.email and user_in.email != current_user.email:
        existing = auth_service.get_user_by_email(user_in.email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            )

    updated_user = auth_service.update_user(current_user, user_in)
    return UserResponse.model_validate(updated_user)
