"""Matching recalls to saved vehicles.

A recall applies to a vehicle when the canonical make and model keys are equal and the
vehicle's model year falls inside the recall's year range. Matching is a single
``INSERT ... SELECT ... ON CONFLICT DO NOTHING``, so it is safe to run as often as
needed: existing matches are untouched and only new ones are created.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from carhub.models import Recall, Vehicle, VehicleRecallMatch

log = logging.getLogger(__name__)

__all__ = ["RecallCounts", "match", "recall_counts"]


def match(
    conn: Connection | Session,
    *,
    vehicle_ids: Sequence[int] | None = None,
    recall_ids: Sequence[int] | None = None,
) -> list[int]:
    """Create any missing matches, optionally limited to some vehicles or recalls.

    Returns the ids of the matches created by this call (empty if there were none).
    """
    candidates = select(Vehicle.id, Recall.id).join(
        Recall,
        and_(
            Recall.make_key == Vehicle.make_key,
            Recall.model_key == Vehicle.model_key,
            Recall.year_from <= Vehicle.model_year,
            Recall.year_to >= Vehicle.model_year,
            Recall.retired_at.is_(None),
        ),
    )
    if vehicle_ids is not None:
        candidates = candidates.where(Vehicle.id.in_(vehicle_ids))
    if recall_ids is not None:
        candidates = candidates.where(Recall.id.in_(recall_ids))

    statement = (
        pg_insert(VehicleRecallMatch)
        .from_select(["vehicle_id", "recall_id"], candidates)
        .on_conflict_do_nothing(index_elements=["vehicle_id", "recall_id"])
        .returning(VehicleRecallMatch.id)
    )
    created = list(conn.execute(statement).scalars())
    if created:
        log.info("Created %d vehicle-recall matches", len(created))
    return created


@dataclass(frozen=True, slots=True)
class RecallCounts:
    total: int = 0
    needing_attention: int = 0


def recall_counts(session: Session, vehicle_ids: Sequence[int]) -> dict[int, RecallCounts]:
    """Matched recalls per vehicle (vehicles without any are omitted)."""
    if not vehicle_ids:
        return {}
    rows = session.execute(
        select(
            VehicleRecallMatch.vehicle_id,
            func.count(),
            func.count().filter(VehicleRecallMatch.status == "needs_attention"),
        )
        .join(Recall, Recall.id == VehicleRecallMatch.recall_id)
        .where(VehicleRecallMatch.vehicle_id.in_(vehicle_ids), Recall.retired_at.is_(None))
        .group_by(VehicleRecallMatch.vehicle_id)
    )
    return {vehicle_id: RecallCounts(total, open_) for vehicle_id, total, open_ in rows.all()}
