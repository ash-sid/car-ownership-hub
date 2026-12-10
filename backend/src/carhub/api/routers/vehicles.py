"""Public vehicle lookups: recalls and complaint history for a make, model and year."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from carhub.db import get_session
from carhub.schemas.vehicles import (
    ComplaintSummaryOut,
    RecallOut,
    VehicleLookupOut,
    VehicleQuery,
)
from carhub.services import vehicles

router = APIRouter(prefix="/vehicles", tags=["vehicles"])

MIN_YEAR = 1900
MAX_YEAR = 2100


@router.get("/lookup")
def lookup(
    session: Annotated[Session, Depends(get_session)],
    make: Annotated[str, Query(min_length=1, max_length=100, examples=["Honda"])],
    model: Annotated[str, Query(min_length=1, max_length=100, examples=["CR-V"])],
    year: Annotated[int, Query(ge=MIN_YEAR, le=MAX_YEAR, examples=[2017])],
) -> VehicleLookupOut:
    """Recalls (NHTSA and Transport Canada) and complaint history for one vehicle.

    Names are matched loosely: case, spacing and punctuation don't matter (``CR-V`` =
    ``crv``), and known aliases are applied (``Chevy`` = ``Chevrolet``).
    Complaint data covers US vehicles only.
    """
    key = vehicles.resolve_vehicle_key(session, make, model)
    recalls = vehicles.recalls_for(session, key, year)
    summary = vehicles.complaint_summary(session, key, year)
    return VehicleLookupOut(
        vehicle=VehicleQuery(
            make=make.strip(),
            model=model.strip(),
            year=year,
            make_key=key.make_key,
            model_key=key.model_key,
        ),
        recalls=[RecallOut.model_validate(r) for r in recalls],
        complaints=ComplaintSummaryOut.model_validate(summary),
    )
