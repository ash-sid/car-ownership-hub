"""Request and response models for the garage."""

from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from carhub.schemas.vehicles import RecallNoticeOut, RecallOut

MAX_ODOMETER_KM = 2_000_000


class VehicleCreate(BaseModel):
    """Either ``vin``, or ``make`` + ``model`` + ``year`` (optionally with a VIN too)."""

    vin: str | None = Field(default=None, max_length=32, examples=["1HGCM82633A004352"])
    make: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1900, le=2100)
    nickname: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def _vin_or_full_name(self) -> Self:
        named = (self.make, self.model, self.year)
        if any(v is not None for v in named) and not all(v is not None for v in named):
            raise ValueError("make, model and year go together: give all three or none.")
        if self.vin is None and self.make is None:
            raise ValueError("Give a VIN, or a make, model and year.")
        return self


class VehicleUpdate(BaseModel):
    nickname: str | None = Field(max_length=60)


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vin: str | None
    make: str
    model: str
    model_year: int
    nickname: str | None
    make_key: str
    model_key: str
    created_at: datetime
    recall_count: int = Field(default=0, description="Recalls that apply to this vehicle.")
    recalls_needing_attention: int = Field(
        default=0, description="Of those, the ones not marked fixed or not applicable."
    )


class OdometerIn(BaseModel):
    km: int = Field(ge=0, le=MAX_ODOMETER_KM)
    read_on: date | None = Field(default=None, description="Defaults to today.")


class OdometerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    km: int
    read_on: date


MatchStatus = Literal["needs_attention", "fixed", "not_applicable"]


class RecallRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: Literal["NHTSA", "TC"]
    campaign_number: str


class MatchedRecallOut(RecallOut):
    matched_at: datetime
    status: MatchStatus
    status_set_at: datetime | None
    note: str | None
    also_published_as: list[RecallRefOut] = Field(
        default_factory=list,
        description="The same recall as published by the other source, if it applies "
        "to this vehicle too (matched by manufacturer code, or by date and system).",
    )


class VehicleRecallsOut(BaseModel):
    vehicle_id: int
    recalls: list[MatchedRecallOut]
    notice: RecallNoticeOut = Field(default_factory=RecallNoticeOut)


class MatchStatusUpdate(BaseModel):
    """Send ``status``, ``note`` or both. A null ``note`` clears it."""

    status: MatchStatus | None = None
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Give a status, a note or both.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status can't be null.")
        return self
