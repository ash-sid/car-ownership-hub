"""Manufacturer communications for one vehicle: possible free repairs and the rest.

NHTSA publishes what manufacturers tell their dealers. Some of it is a program that pays
for a repair outside the normal warranty (an extension, a customer satisfaction program,
a service campaign), which owners often learn about only by letter. Those are returned as
``free_repairs``. Ordinary repair bulletins are only counted and grouped by system, since
there are thousands and most concern a single dealer repair. Paperwork (``admin``) is not
shown at all.
"""

from dataclasses import dataclass, field
from datetime import date
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from carhub.models import Communication, CommunicationVehicle
from carhub.pipeline.communication_text import excerpt
from carhub.services.vehicles import ComponentCount, VehicleKey

FREE_REPAIR_KINDS = ("extension", "campaign")
MAX_COMPONENT_GROUPS = 5
UNKNOWN_COMPONENT = "Other"


def record_url(nhtsa_id: int, communicated_on: date | None, added_on: date) -> str:
    """NHTSA's PDF of the communication. Its folder is the year the manufacturer
    communicated it (checked against real records: it differs from the year NHTSA added
    it in a few cases), falling back to the added year. Records before about 2021 mostly
    have no PDF, which is why ``search_url`` exists."""
    year = (communicated_on or added_on).year
    return f"https://static.nhtsa.gov/odi/tsbs/{year}/MC-{nhtsa_id}-0001.pdf"


def search_url(document_id: str) -> str:
    """NHTSA's site search for the manufacturer's document number, for records without a
    PDF. (nhtsa.gov refuses automated requests, so this link cannot be checked by a test.)"""
    return f"https://www.nhtsa.gov/search?q={quote(document_id)}"


@dataclass(frozen=True, slots=True)
class Program:
    nhtsa_id: int
    document_id: str
    kind: str
    kind_source: str
    excerpt: str
    communicated_on: date | None
    added_on: date
    components: str | None


@dataclass(frozen=True, slots=True)
class CommunicationsView:
    free_repairs: list[Program] = field(default_factory=list)
    other_total: int = 0
    other_by_component: list[ComponentCount] = field(default_factory=list)


def _top_component(components: str | None) -> str:
    head = (components or "").split(":", 1)[0].strip()
    return head.title() if head else UNKNOWN_COMPONENT


def programs_for(session: Session, key: VehicleKey, year: int) -> CommunicationsView:
    """Communications covering this make, model and model year, from live records."""
    rows = session.execute(
        select(Communication)
        .join(CommunicationVehicle, CommunicationVehicle.communication_id == Communication.id)
        .where(
            CommunicationVehicle.make_key == key.make_key,
            CommunicationVehicle.model_key == key.model_key,
            CommunicationVehicle.year_from <= year,
            CommunicationVehicle.year_to >= year,
            Communication.retired_at.is_(None),
            Communication.kind != "admin",
        )
        .distinct()
        .order_by(
            Communication.communicated_on.desc().nulls_last(),
            Communication.added_on.desc(),
            Communication.nhtsa_id.desc(),
        )
    ).scalars()

    free: list[Program] = []
    seen: set[str] = set()
    other = 0
    counts: dict[str, int] = {}
    for comm in rows:
        if comm.kind in FREE_REPAIR_KINDS:
            # A manufacturer often files one program several times (revisions, one
            # filing per model line). Rows arrive newest first, so the first one wins.
            program_key = comm.campaign_id or comm.document_id or str(comm.nhtsa_id)
            if program_key in seen:
                continue
            seen.add(program_key)
            free.append(
                Program(
                    nhtsa_id=comm.nhtsa_id,
                    document_id=comm.document_id,
                    kind=comm.kind,
                    kind_source=comm.kind_source,
                    excerpt=excerpt(comm.summary),
                    communicated_on=comm.communicated_on,
                    added_on=comm.added_on,
                    components=comm.components,
                )
            )
        else:
            other += 1
            name = _top_component(comm.components)
            counts[name] = counts.get(name, 0) + 1

    top = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:MAX_COMPONENT_GROUPS]
    return CommunicationsView(
        free_repairs=free,
        other_total=other,
        other_by_component=[ComponentCount(component=name, count=n) for name, n in top],
    )
