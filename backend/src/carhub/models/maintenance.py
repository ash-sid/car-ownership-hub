"""Services owners log for their vehicles, and how often each should be done."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base

# The services owners can log. "other" takes a label of the owner's choosing. A fixed
# list means a logged service and its interval always match; free text wouldn't
# ("oil" vs "oil change").
SERVICE_TYPES = (
    "oil_change",
    "tire_rotation",
    "tire_replacement",
    "brake_pads",
    "brake_fluid",
    "coolant",
    "transmission_fluid",
    "air_filter",
    "cabin_air_filter",
    "spark_plugs",
    "battery",
    "wiper_blades",
    "inspection",
    "other",
)

_SERVICE_TYPE_CHECK = "service_type IN ({})".format(", ".join(f"'{t}'" for t in SERVICE_TYPES))
_LABEL_CHECK = "(service_type = 'other') = (label IS NOT NULL)"


class MaintenanceLog(Base):
    """A service done on a vehicle.

    ``label_key`` is the matching key of ``label`` (empty unless the type is
    ``other``), so "Timing belt" and "timing  belt" count as the same service.
    """

    __tablename__ = "maintenance_logs"
    __table_args__ = (
        CheckConstraint(_SERVICE_TYPE_CHECK, name="service_type"),
        CheckConstraint(_LABEL_CHECK, name="label_only_for_other"),
        CheckConstraint("km >= 0", name="km_non_negative"),
        Index(
            "ix_maintenance_logs_vehicle_service",
            "vehicle_id",
            "service_type",
            "label_key",
            "serviced_on",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    service_type: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    label_key: Mapped[str] = mapped_column(Text, server_default="")
    serviced_on: Mapped[date] = mapped_column(Date)
    km: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ServiceInterval(Base):
    """How often a service should be done on a vehicle: every ``every_km`` km or
    ``every_months`` months, whichever comes first (either may be left out)."""

    __tablename__ = "service_intervals"
    __table_args__ = (
        UniqueConstraint("vehicle_id", "service_type", "label_key"),
        CheckConstraint(_SERVICE_TYPE_CHECK, name="service_type"),
        CheckConstraint(_LABEL_CHECK, name="label_only_for_other"),
        CheckConstraint("every_km IS NOT NULL OR every_months IS NOT NULL", name="has_limit"),
        CheckConstraint("every_km > 0", name="every_km_positive"),
        CheckConstraint("every_months > 0", name="every_months_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    service_type: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    label_key: Mapped[str] = mapped_column(Text, server_default="")
    every_km: Mapped[int | None] = mapped_column(Integer)
    every_months: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
