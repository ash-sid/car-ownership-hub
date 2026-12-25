"""Matching recalls to saved vehicles.

A recall applies to a vehicle when the canonical make and model keys are equal and the
vehicle's model year falls inside the recall's year range. Matching is a single
``INSERT ... SELECT ... ON CONFLICT DO NOTHING``, so it is safe to run as often as
needed: existing matches are untouched and only new ones are created.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, Integer, bindparam, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from carhub.models import Recall, VehicleRecallMatch

log = logging.getLogger(__name__)

__all__ = ["RecallCounts", "match", "recall_counts"]


# One recall campaign can be stored as several rows: the sources list a model under each
# of its spellings (C300, C400, AMG C63), and aliases fold those into one model key. A
# vehicle gets one match per campaign, so it is counted, listed and emailed once.
_MATCH = text(
    """
    WITH candidates AS (
        SELECT DISTINCT ON (v.id, r.source, r.campaign_number)
               v.id AS vehicle_id, r.id AS recall_id
        FROM vehicles v
        JOIN recalls r
          ON r.make_key = v.make_key AND r.model_key = v.model_key
         AND r.year_from <= v.model_year AND r.year_to >= v.model_year
         AND r.retired_at IS NULL
        WHERE (CAST(:vehicle_ids AS int[]) IS NULL OR v.id = ANY(CAST(:vehicle_ids AS int[])))
          AND (CAST(:recall_ids AS int[]) IS NULL OR r.id = ANY(CAST(:recall_ids AS int[])))
        ORDER BY v.id, r.source, r.campaign_number, r.id
    )
    INSERT INTO vehicle_recall_matches (vehicle_id, recall_id)
    SELECT c.vehicle_id, c.recall_id
    FROM candidates c
    JOIN recalls cr ON cr.id = c.recall_id
    WHERE NOT EXISTS (
        SELECT 1
        FROM vehicle_recall_matches m
        JOIN recalls mr ON mr.id = m.recall_id
        WHERE m.vehicle_id = c.vehicle_id AND m.recall_id <> c.recall_id
          AND mr.source = cr.source AND mr.campaign_number = cr.campaign_number
          AND mr.retired_at IS NULL
    )
    ON CONFLICT (vehicle_id, recall_id) DO NOTHING
    RETURNING id
    """
).bindparams(
    bindparam("vehicle_ids", type_=ARRAY(Integer)), bindparam("recall_ids", type_=ARRAY(Integer))
)

# A source that corrects a model's spelling retires the old row and adds a new one for
# the same campaign. The owner has already seen and perhaps settled that campaign, so
# the new match takes over the old one's status, note and notified time.
_INHERIT = text(
    """
    UPDATE vehicle_recall_matches n
    SET status = s.status, note = s.note, notified_at = s.notified_at,
        status_set_at = s.status_set_at
    FROM (
        SELECT DISTINCT ON (n2.id) n2.id AS nid, o.status, o.note, o.notified_at,
               o.status_set_at
        FROM vehicle_recall_matches n2
        JOIN recalls nr ON nr.id = n2.recall_id
        JOIN vehicle_recall_matches o ON o.vehicle_id = n2.vehicle_id AND o.id <> n2.id
        JOIN recalls orr ON orr.id = o.recall_id
         AND orr.source = nr.source AND orr.campaign_number = nr.campaign_number
        WHERE n2.id = ANY(:ids)
        ORDER BY n2.id, o.status_set_at DESC NULLS LAST, o.id
    ) s
    WHERE n.id = s.nid
    RETURNING n.id, n.notified_at
    """
).bindparams(bindparam("ids", type_=ARRAY(Integer)))


def match(
    conn: Connection | Session,
    *,
    vehicle_ids: Sequence[int] | None = None,
    recall_ids: Sequence[int] | None = None,
) -> list[int]:
    """Create any missing matches, optionally limited to some vehicles or recalls.

    Returns the ids of the matches created by this call that the owner still has to be
    told about (empty if there were none). A match that takes over a retired
    duplicate's state is not returned when that state says the owner was told.
    """
    created = list(
        conn.execute(
            _MATCH,
            {
                "vehicle_ids": list(vehicle_ids) if vehicle_ids is not None else None,
                "recall_ids": list(recall_ids) if recall_ids is not None else None,
            },
        ).scalars()
    )
    if not created:
        return []
    log.info("Created %d vehicle-recall matches", len(created))
    inherited = {row.id: row.notified_at for row in conn.execute(_INHERIT, {"ids": created})}
    return [match_id for match_id in created if inherited.get(match_id) is None]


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
