"""Request and response models for service logs, intervals and maintenance status."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from carhub.schemas.garage import MAX_ODOMETER_KM

ServiceType = Literal[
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
]
LABEL_RULE = "label is required for 'other' and not allowed otherwise."
MAX_EVERY_KM = 1_000_000
MAX_EVERY_MONTHS = 240


class ServiceTypeOut(BaseModel):
    value: ServiceType
    label: str


class _Labelled(BaseModel):
    service_type: ServiceType
    label: str | None = Field(default=None, max_length=60, description="Only for 'other'.")

    @field_validator("label")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        # One line: the label appears in reminder email subjects.
        return (" ".join(value.split()) or None) if value is not None else None

    @model_validator(mode="after")
    def _label_matches_type(self) -> Self:
        if (self.service_type == "other") != (self.label is not None):
            raise ValueError(LABEL_RULE)
        if self.label is not None and not any(c.isalnum() for c in self.label):
            raise ValueError("label needs at least one letter or digit.")
        return self


class ServiceLogIn(_Labelled):
    serviced_on: date | None = Field(default=None, description="Defaults to today.")
    km: int | None = Field(default=None, ge=0, le=MAX_ODOMETER_KM)
    notes: str | None = Field(default=None, max_length=2000)


class ServiceLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service_type: ServiceType
    label: str | None
    serviced_on: date
    km: int | None
    notes: str | None


class _Limits(BaseModel):
    every_km: int | None = Field(default=None, ge=1, le=MAX_EVERY_KM)
    every_months: int | None = Field(default=None, ge=1, le=MAX_EVERY_MONTHS)


class IntervalIn(_Labelled, _Limits):
    last_done_on: date | None = Field(
        default=None, description="When it was last done, if not logged yet. Logs the service."
    )
    last_done_km: int | None = Field(default=None, ge=0, le=MAX_ODOMETER_KM)

    @model_validator(mode="after")
    def _has_limit(self) -> Self:
        if self.every_km is None and self.every_months is None:
            raise ValueError("Give every_km, every_months or both.")
        if self.last_done_km is not None and self.last_done_on is None:
            raise ValueError("last_done_km needs last_done_on.")
        return self


class IntervalUpdate(_Limits):
    """Send only the limits to change; null removes one (one must remain)."""


class IntervalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service_type: ServiceType
    label: str | None
    every_km: int | None
    every_months: int | None


class EstimatedKmOut(BaseModel):
    km: int
    as_of: date
    km_per_day: float | None = Field(
        description="Average driving used for the estimate; null when the readings are too "
        "few or too close together, in which case km is the latest reading."
    )


class IntervalStatusOut(IntervalOut):
    last_done_on: date | None
    last_done_km: int | None
    due_on: date | None
    due_km: int | None
    status: Literal["ok", "due_soon", "overdue", "no_history", "needs_km"]


class MaintenanceOut(BaseModel):
    estimated_km: EstimatedKmOut | None
    intervals: list[IntervalStatusOut]
