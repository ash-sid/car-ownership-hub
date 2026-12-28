"""SQLAlchemy models. Import every model module here so Alembic sees the full metadata."""

from carhub.models.alias import ModelAlias
from carhub.models.base import Base
from carhub.models.communication import (
    COMMUNICATION_KINDS,
    Communication,
    CommunicationVehicle,
)
from carhub.models.complaint import Complaint
from carhub.models.data_quality import DataQualityAlert
from carhub.models.ingestion import IngestionRun
from carhub.models.job import Job
from carhub.models.maintenance import (
    SERVICE_TYPES,
    MaintenanceLog,
    ServiceInterval,
    ServiceReminder,
)
from carhub.models.match import VehicleRecallMatch
from carhub.models.recall import Recall
from carhub.models.spike import ComplaintSpike, VehicleSpikeAlert
from carhub.models.user import User
from carhub.models.vehicle import OdometerReading, Vehicle

__all__ = [
    "COMMUNICATION_KINDS",
    "SERVICE_TYPES",
    "Base",
    "Communication",
    "CommunicationVehicle",
    "Complaint",
    "ComplaintSpike",
    "DataQualityAlert",
    "IngestionRun",
    "Job",
    "MaintenanceLog",
    "ModelAlias",
    "OdometerReading",
    "Recall",
    "ServiceInterval",
    "ServiceReminder",
    "User",
    "Vehicle",
    "VehicleRecallMatch",
    "VehicleSpikeAlert",
]
