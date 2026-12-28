"""Response models for vehicle lookups."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from carhub.services import communications, recall_notice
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


class CommunicationOut(BaseModel):
    """A manufacturer program that may pay for a repair (see services/communications.py)."""

    nhtsa_id: int
    document_id: str
    kind: Literal["extension", "campaign"]
    kind_source: Literal["type", "text"] = Field(
        description="'text' means NHTSA filed it as an ordinary bulletin and we judged it a "
        "program from its wording, so it may not be one."
    )
    excerpt: str
    communicated_on: date | None
    added_on: date
    components: str | None
    record_url: str = Field(description="NHTSA's PDF of the document; older records may lack it.")
    search_url: str = Field(description="NHTSA search for the manufacturer's document number.")

    @classmethod
    def from_program(cls, program: communications.Program) -> "CommunicationOut":
        return cls(
            nhtsa_id=program.nhtsa_id,
            document_id=program.document_id,
            kind=program.kind,
            kind_source=program.kind_source,
            excerpt=program.excerpt,
            communicated_on=program.communicated_on,
            added_on=program.added_on,
            components=program.components,
            record_url=communications.record_url(
                program.nhtsa_id, program.communicated_on, program.added_on
            ),
            search_url=communications.search_url(program.document_id or str(program.nhtsa_id)),
        )


class OtherCommunicationsOut(BaseModel):
    """Ordinary repair bulletins, counted rather than listed."""

    total: int = 0
    by_component: list[ComponentCountOut] = []

    @classmethod
    def from_view(cls, view: communications.CommunicationsView) -> "OtherCommunicationsOut":
        return cls(
            total=view.other_total,
            by_component=[ComponentCountOut.model_validate(c) for c in view.other_by_component],
        )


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
    free_repairs: list[CommunicationOut] = Field(
        default=[],
        description="Manufacturer programs that may pay for a repair, newest first.",
    )
    other_communications: OtherCommunicationsOut = Field(default_factory=OtherCommunicationsOut)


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
    free_repairs: list[CommunicationOut] = []
    other_communications: OtherCommunicationsOut = Field(default_factory=OtherCommunicationsOut)
