"""
Compatibility shim — re-exports Base from app.database.base so that any
module importing `from app.core.database import Base` continues to work.
"""
from app.database.base import Base  # noqa: F401

__all__ = ["Base"]
