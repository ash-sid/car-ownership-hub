"""SQLAlchemy models. Import every model module here so Alembic sees the full metadata."""

from carhub.models.alias import ModelAlias
from carhub.models.base import Base
from carhub.models.complaint import Complaint
from carhub.models.ingestion import IngestionRun
from carhub.models.recall import Recall
from carhub.models.user import User

__all__ = ["Base", "Complaint", "IngestionRun", "ModelAlias", "Recall", "User"]
