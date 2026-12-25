"""Resolving vehicle names and looking up their recalls and complaints."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import Integer, func, literal_column, select, text
from sqlalchemy.orm import Session

from carhub.models import Complaint, Recall
from carhub.naming import name_key


@dataclass(frozen=True, slots=True)
class VehicleKey:
    """Canonical make/model keys, as stored on recalls and complaints."""

    make_key: str
    model_key: str


@dataclass(frozen=True, slots=True)
class ComponentCount:
    component: str
    count: int


@dataclass(frozen=True, slots=True)
class ComplaintSummary:
    total: int
    crashes: int
    fires: int
    injuries: int
    deaths: int
    top_components: list[ComponentCount]
    latest_received: date | None


def resolve_vehicle_key(session: Session, make: str, model: str) -> VehicleKey:
    """Turn a user-entered make and model into canonical keys, applying aliases."""
    row = session.execute(
        text("SELECT make_key, model_key FROM canonical_vehicle_key(:make, :model)"),
        {"make": name_key(make), "model": name_key(model)},
    ).one()
    return VehicleKey(make_key=row.make_key, model_key=row.model_key)


def recalls_for(session: Session, key: VehicleKey, year: int) -> list[Recall]:
    """Recalls from every source that cover this vehicle and model year, newest first."""
    query = (
        select(Recall)
        .where(
            Recall.make_key == key.make_key,
            Recall.model_key == key.model_key,
            Recall.year_from <= year,
            Recall.year_to >= year,
            Recall.retired_at.is_(None),
        )
        .order_by(Recall.recall_date.desc().nulls_last(), Recall.source, Recall.id)
    )
    # One campaign can be stored under several spellings of the model (see matching.py);
    # list it once.
    seen: set[tuple[str, str]] = set()
    unique = []
    for recall in session.scalars(query):
        key_ = (recall.source, recall.campaign_number)
        if key_ not in seen:
            seen.add(key_)
            unique.append(recall)
    return unique


def complaint_summary(
    session: Session, key: VehicleKey, year: int, top_n: int = 5
) -> ComplaintSummary:
    """Totals and most-complained-about components for this vehicle and model year.

    One complaint that names several components appears on several lines sharing an
    ODI number. Totals count each complaint once; the component ranking counts each
    component mention. Components are grouped by their top-level system (the text
    before the first ``:``), e.g. ``ENGINE AND ENGINE COOLING:COOLING SYSTEM`` counts
    toward ``ENGINE AND ENGINE COOLING``.
    """
    matches_vehicle = (
        Complaint.make_key == key.make_key,
        Complaint.model_key == key.model_key,
        Complaint.model_year == year,
        Complaint.retired_at.is_(None),
    )

    per_complaint = (
        select(
            func.coalesce(Complaint.odi_number, Complaint.cmplid).label("complaint"),
            func.bool_or(Complaint.crash).label("crash"),
            func.bool_or(Complaint.fire).label("fire"),
            func.max(Complaint.injured).label("injured"),
            func.max(Complaint.deaths).label("deaths"),
            func.max(Complaint.received_date).label("received"),
        )
        .where(*matches_vehicle)
        .group_by(literal_column("complaint"))
        .subquery()
    )
    totals = session.execute(
        select(
            func.count(),
            func.count().filter(per_complaint.c.crash),
            func.count().filter(per_complaint.c.fire),
            func.coalesce(func.sum(per_complaint.c.injured), 0).cast(Integer),
            func.coalesce(func.sum(per_complaint.c.deaths), 0).cast(Integer),
            func.max(per_complaint.c.received),
        )
    ).one()

    system = func.split_part(func.coalesce(Complaint.component, "UNKNOWN OR OTHER"), ":", 1)
    ranking = session.execute(
        select(system.label("system"), func.count().label("n"))
        .where(*matches_vehicle)
        .group_by(literal_column("system"))
        .order_by(literal_column("n").desc(), literal_column("system"))
        .limit(top_n)
    ).all()

    return ComplaintSummary(
        total=totals[0],
        crashes=totals[1],
        fires=totals[2],
        injuries=totals[3],
        deaths=totals[4],
        latest_received=totals[5],
        top_components=[ComponentCount(component=r.system, count=r.n) for r in ranking],
    )
