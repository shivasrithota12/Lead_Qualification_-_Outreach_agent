"""
Models package — import all ORM models here so that:
  1. SQLAlchemy's mapper registry knows about every table.
  2. Alembic's env.py can do `from app.models import *` to pick up metadata.
  3. Application code can do `from app.models import User, Lead, ...`
"""
from app.models.audit_log import AuditLog
from app.models.email_draft import EmailDraft
from app.models.lead import Lead
from app.models.outreach import OutreachMessage
from app.models.user import User

__all__ = [
    "AuditLog",
    "EmailDraft",
    "Lead",
    "OutreachMessage",
    "User",
]
