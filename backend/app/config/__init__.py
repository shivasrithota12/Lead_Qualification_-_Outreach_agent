"""
Application configuration loaded from environment variables / .env file.
All settings are accessed via the `settings` singleton at module bottom.

Importing:
    from app.config import settings          # env/app settings
    from app.config.icp import icp_config    # ICP matching config
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./app.db"

    # ── Security ──────────────────────────────────────────────────────────────
    SECRET_KEY: str = "change-me-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # ── OpenAI ────────────────────────────────────────────────────────────────
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"

    # ── Email ─────────────────────────────────────────────────────────────────
    # Selects the active email provider at startup.
    # Valid values: "mock" | "gmail" | "sendgrid"
    EMAIL_PROVIDER: str = "mock"

    # SendGrid
    SENDGRID_API_KEY: str = ""
    SENDGRID_FROM_EMAIL: str = "noreply@example.com"

    # Gmail (OAuth2 service account or app password)
    GMAIL_USER: str = ""
    GMAIL_APP_PASSWORD: str = ""

    # ── App meta ──────────────────────────────────────────────────────────────
    APP_TITLE: str = "Lead Qualification & Outreach Agent"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    # Pydantic-settings: read from backend/.env if it exists
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (created once per process)."""
    return Settings()


# Convenience singleton — import this throughout the app
settings: Settings = get_settings()
