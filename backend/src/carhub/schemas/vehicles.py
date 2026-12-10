"""Response models for vehicle lookups."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict


class RecallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: Literal["NHTSA", "TC"]
    campaign_number: str
    make: str
    model: str
    year_from: int
    year_to: int
    component: str | None
    summary: str | None
    consequence: str | None
    remedy: str | None
    manufacturer_campaign_number: str | None
    units_affected: int | None
    recall_date: date | None


class ComponentCountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    component: str
    count: int


class ComplaintSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int
    crashes: int
    fires: int
    injuries: int
    deaths: int
    latest_received: date | None
    top_components: list[ComponentCountOut]


class VehicleQuery(BaseModel):
    make: str
    model: str
    year: int
    make_key: str
    model_key: str


class VehicleLookupOut(BaseModel):
    vehicle: VehicleQuery
    recalls: list[RecallOut]
    complaints: ComplaintSummaryOut


class DecodedVinOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vin: str
    make: str
    model: str
    model_year: int
    trim: str | None
    body_class: str | None
    vehicle_type: str | None
    manufacturer: str | None
    check_digit_valid: bool
    warnings: list[str]
    make_key: str
    model_key: str
