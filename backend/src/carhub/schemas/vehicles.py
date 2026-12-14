"""Response models for vehicle lookups."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from carhub.services import recall_notice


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

    @computed_field  # type: ignore[prop-decorator]
    @property
    def official_url(self) -> str:
        """This recall on the publisher's site (NHTSA or Transport Canada)."""
        return recall_notice.official_recall_url(self.source, self.campaign_number)


class VinCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    label: str
    url: str | None
    how: str


class RecallNoticeOut(BaseModel):
    """Why a listed recall may not apply to one specific car, and how to check."""

    disclaimer: str = recall_notice.DISCLAIMER
    vin_checks: list[VinCheckOut] = [
        VinCheckOut.model_validate(check) for check in recall_notice.VIN_CHECKS
    ]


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


class VinRecallsOut(BaseModel):
    vehicle: DecodedVinOut
    recalls: list[RecallOut]
    notice: RecallNoticeOut = Field(default_factory=RecallNoticeOut)
