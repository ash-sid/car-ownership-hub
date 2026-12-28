"""Response models for vehicle lookups."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from carhub.services import recall_notice
from carhub.services.spikes import LIMITED_HISTORY_NOTE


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

    @classmethod
    def for_make(cls, make_key: str) -> "RecallNoticeOut":
        """The notice with the maker's own VIN page added, when we know it."""
        return cls(
            vin_checks=[
                VinCheckOut.model_validate(check) for check in recall_notice.notice_checks(make_key)
            ]
        )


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


class ComplaintSpikeOut(BaseModel):
    """A month when complaints about one system rose well above the 12 months before."""

    model_config = ConfigDict(from_attributes=True)

    system: str
    period: date = Field(description="First day of the month.")
    count: int = Field(description="Complaints received that month.")
    baseline_mean: float = Field(description="Average a month over the 12 months before.")
    limited_history: bool
    note: str | None = Field(
        default=None, description="Caveat to show with it, e.g. for a new model year."
    )

    @model_validator(mode="after")
    def _limited_history_note(self) -> Self:
        if self.limited_history and self.note is None:
            self.note = LIMITED_HISTORY_NOTE
        return self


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
    complaint_spikes: list[ComplaintSpikeOut] = Field(
        description="Complaint spikes in the last 12 finished months, newest first. "
        "A spike is a rise in reports, not a confirmed defect."
    )
    notice: RecallNoticeOut = Field(
        default_factory=RecallNoticeOut,
        description="Where to check the exact car, including the maker's own VIN page.",
    )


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
