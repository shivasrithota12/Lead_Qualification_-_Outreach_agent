"""
Declarative Base shared by all ORM models.

Import Base from here in every model file:
    from app.database.base import Base
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """All SQLAlchemy ORM models inherit from this class."""
    pass
