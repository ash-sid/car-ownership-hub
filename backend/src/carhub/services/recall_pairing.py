"""Recognising one recall published by both NHTSA and Transport Canada.

The two sources number campaigns differently, and the manufacturer's own campaign
number (which both carry) is often written differently or differs outright: Honda
files a recall with Transport Canada as ``HN49`` and with NHTSA as ``C2N, P2O``. So two
records for the same vehicle are treated as one recall when they come from different
sources and either

* share a manufacturer campaign code (a token with a digit in it) and were issued
  within a year of each other, or
* were issued within a week of each other and concern the same system (each source's
  component names are mapped to a few shared categories).

Checked against the full datasets, this finds every pair that a shared manufacturer
code within 90 days identifies, and about 9 in 10 of its pairings are such a pair.
Most of the rest come from NHTSA splitting one Canadian recall into several campaigns.
A wrong pairing costs little, since every record stays listed with its own link.
"""

import re
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Protocol

CODE_WINDOW = timedelta(days=365)
DATE_WINDOW = timedelta(days=7)

_NHTSA_CATEGORIES: dict[str, frozenset[str]] = {
    "AIR BAGS": frozenset({"restraints"}),
    "SEAT BELTS": frozenset({"restraints"}),
    "SEATS": frozenset({"restraints"}),
    "CHILD SEAT": frozenset({"restraints"}),
    "STEERING": frozenset({"steering"}),
    "STRUCTURE": frozenset({"structure"}),
    "LATCHES/LOCKS/LINKAGES": frozenset({"structure"}),
    "TRAILER HITCHES": frozenset({"structure"}),
    "SUSPENSION": frozenset({"suspension"}),
    "WHEELS": frozenset({"wheels"}),
    "TIRES": frozenset({"wheels"}),
    "ENGINE AND ENGINE COOLING": frozenset({"engine"}),
    "ENGINE": frozenset({"engine"}),
    "POWER TRAIN": frozenset({"powertrain"}),
    "HYBRID PROPULSION SYSTEM": frozenset({"powertrain", "electrical"}),
    "VEHICLE SPEED CONTROL": frozenset({"powertrain", "electrical"}),
    "ELECTRICAL SYSTEM": frozenset({"electrical"}),
    "COMMUNICATION": frozenset({"electrical"}),
    "EXTERIOR LIGHTING": frozenset({"lights", "electrical"}),
    "INTERIOR LIGHTING": frozenset({"lights", "electrical"}),
    "BACK OVER PREVENTION": frozenset({"visibility", "electrical"}),
    "VISIBILITY": frozenset({"visibility"}),
    "VISIBILITY/WIPER": frozenset({"visibility"}),
    "FORWARD COLLISION AVOIDANCE": frozenset({"electrical", "brakes"}),
    "LANE DEPARTURE": frozenset({"electrical"}),
    "SERVICE BRAKES": frozenset({"brakes"}),
    "SERVICE BRAKES, HYDRAULIC": frozenset({"brakes"}),
    "SERVICE BRAKES, AIR": frozenset({"brakes"}),
    "SERVICE BRAKES, ELECTRIC": frozenset({"brakes"}),
    "PARKING BRAKE": frozenset({"brakes"}),
    "AUTOHOLD BRAKE SYSTEM/BRAKE HOLD": frozenset({"brakes"}),
    "ELECTRONIC STABILITY CONTROL": frozenset({"brakes"}),
    "ELECTRONIC STABILITY CONTROL (ESC)": frozenset({"brakes"}),
    "TRACTION CONTROL SYSTEM": frozenset({"brakes"}),
    "FUEL SYSTEM, GASOLINE": frozenset({"fuel"}),
    "FUEL SYSTEM, DIESEL": frozenset({"fuel"}),
    "FUEL SYSTEM, OTHER": frozenset({"fuel"}),
    "FUEL/PROPULSION SYSTEM": frozenset({"fuel"}),
}

_TC_CATEGORIES: dict[str, frozenset[str]] = {
    "Airbag": frozenset({"restraints"}),
    "Seats And Restraints": frozenset({"restraints"}),
    "Brakes": frozenset({"brakes"}),
    "Steering": frozenset({"steering"}),
    "Fuel System": frozenset({"fuel"}),
    "Emissions": frozenset({"fuel", "engine"}),
    "Engine": frozenset({"engine"}),
    "Powertrain": frozenset({"powertrain"}),
    "High Voltage": frozenset({"electrical", "powertrain"}),
    "Electrical": frozenset({"electrical"}),
    "Lights And Instruments": frozenset({"lights", "electrical"}),
    "Structure": frozenset({"structure"}),
    "Suspension": frozenset({"suspension"}),
    "Wheels": frozenset({"wheels"}),
    "Tires": frozenset({"wheels"}),
    "Visual System": frozenset({"visibility"}),
    "Heater And Defroster": frozenset({"visibility"}),
}

_OTHER = frozenset({"other"})
_YEAR = re.compile(r"^(19|20)\d\d$")


class RecallLike(Protocol):
    @property
    def source(self) -> str: ...
    @property
    def component(self) -> str | None: ...
    @property
    def recall_date(self) -> date | None: ...
    @property
    def manufacturer_campaign_number(self) -> str | None: ...


def categories(source: str, component: str | None) -> frozenset[str]:
    """Broad system categories for a recall's component text."""
    table = _NHTSA_CATEGORIES if source == "NHTSA" else _TC_CATEGORIES
    found: set[str] = set()
    for part in (component or "").split(";"):
        name = part.strip()
        if not name:
            continue
        top = name.split(":")[0] if source == "NHTSA" else name
        found |= table.get(top, _OTHER)
    return frozenset(found) or _OTHER


def campaign_codes(manufacturer_campaign_number: str | None) -> frozenset[str]:
    """Code-like tokens in a manufacturer campaign number ("HP27 / HP28" -> HP27, HP28).

    Tokens need a digit and three characters, so filler such as "Refer to Comments"
    and short words don't count; bare years don't either.
    """
    if not manufacturer_campaign_number:
        return frozenset()
    tokens = re.split(r"[^A-Z0-9]+", manufacturer_campaign_number.upper())
    return frozenset(
        t for t in tokens if len(t) >= 3 and any(c.isdigit() for c in t) and not _YEAR.match(t)
    )


def same_recall(a: RecallLike, b: RecallLike) -> bool:
    """Whether two recall records (already matched to one vehicle) are the same recall
    as published by both sources."""
    if a.source == b.source or a.recall_date is None or b.recall_date is None:
        return False
    apart = abs(a.recall_date - b.recall_date)
    if apart <= CODE_WINDOW and campaign_codes(a.manufacturer_campaign_number) & campaign_codes(
        b.manufacturer_campaign_number
    ):
        return True
    # Components that map to no shared category ("other") say nothing about being the
    # same recall, so two unrelated ones a few days apart are not paired.
    shared = categories(a.source, a.component) & categories(b.source, b.component)
    return apart <= DATE_WINDOW and bool(shared - _OTHER)


def group_same[T: RecallLike](recalls: Sequence[T]) -> list[list[T]]:
    """Group records that are the same recall. Groups keep input order, and the
    first group member is the NHTSA record when there is one (its text is split into
    summary, consequence and remedy, which reads better)."""
    parent = list(range(len(recalls)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(recalls)):
        for j in range(i + 1, len(recalls)):
            if same_recall(recalls[i], recalls[j]):
                parent[root(j)] = root(i)

    groups: dict[int, list[T]] = {}
    for i, recall in enumerate(recalls):
        groups.setdefault(root(i), []).append(recall)
    return [sorted(g, key=lambda r: r.source != "NHTSA") for g in groups.values()]
