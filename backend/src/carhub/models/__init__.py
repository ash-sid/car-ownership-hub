"""SQLAlchemy models. Import every model module here so Alembic sees the full metadata."""

from carhub.models.base import Base

__all__ = ["Base"]
