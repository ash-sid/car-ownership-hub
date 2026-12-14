"""SQLAlchemy models. Import every model module here so Alembic sees the full metadata."""

from carhub.models.alias import ModelAlias
from carhub.models.base import Base
from carhub.models.complaint import Complaint
from carhub.models.ingestion import IngestionRun
from carhub.models.job import Job
from carhub.models.match import VehicleRecallMatch
from carhub.models.recall import Recall
from carhub.models.user import User
from carhub.models.vehicle import OdometerReading, Vehicle

__all__ = [
    "Base",
    "Complaint",
    "IngestionRun",
    "Job",
    "ModelAlias",
    "OdometerReading",
    "Recall",
    "User",
    "Vehicle",
    "VehicleRecallMatch",
]
