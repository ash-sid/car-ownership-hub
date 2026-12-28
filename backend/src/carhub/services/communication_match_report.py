"""How well the model names in manufacturer communications match known vehicles.

Bulletins spell models their own way (``F-250 SD``, ``RX350``), so a vehicle that has
recalls may show no bulletins, or the reverse. This report lists, for the busiest makes,
how many bulletin vehicle rows use a make and model that some recall or complaint also
uses. Run it to decide which entries to add to ``model_aliases.csv``::

    python -m carhub.services.communication_match_report
"""

import sys
from dataclasses import dataclass

from sqlalchemy import Connection, text

from carhub.db import get_engine


@dataclass(frozen=True, slots=True)
class MakeRate:
    make: str
    vehicle_rows: int
    matched: int

    @property
    def share(self) -> float:
        return self.matched / self.vehicle_rows if self.vehicle_rows else 0.0


_RATES = text(
    """
    WITH known AS (
        SELECT make_key, model_key FROM recalls
        UNION
        SELECT make_key, model_key FROM complaints
    )
    SELECT cv.make_key AS make,
           count(*) AS vehicle_rows,
           count(*) FILTER (WHERE k.make_key IS NOT NULL) AS matched
    FROM communication_vehicles cv
    LEFT JOIN known k ON k.make_key = cv.make_key AND k.model_key = cv.model_key
    GROUP BY cv.make_key
    ORDER BY vehicle_rows DESC, make
    LIMIT :n
    """
)

_UNMATCHED = text(
    """
    WITH known AS (
        SELECT make_key, model_key FROM recalls
        UNION
        SELECT make_key, model_key FROM complaints
    )
    SELECT cv.model_key, min(cv.model) AS example, count(*) AS vehicle_rows
    FROM communication_vehicles cv
    LEFT JOIN known k ON k.make_key = cv.make_key AND k.model_key = cv.model_key
    WHERE cv.make_key = :make AND k.make_key IS NULL
    GROUP BY cv.model_key
    ORDER BY vehicle_rows DESC
    LIMIT :n
    """
)


def match_rates(conn: Connection, top_n: int = 15) -> list[MakeRate]:
    """Match rate for the ``top_n`` makes with the most bulletin vehicle rows."""
    return [MakeRate(r.make, r.vehicle_rows, r.matched) for r in conn.execute(_RATES, {"n": top_n})]


def unmatched_models(conn: Connection, make_key: str, top_n: int = 10) -> list[tuple[str, int]]:
    """The models of one make with the most bulletin rows and no recall or complaint twin."""
    rows = conn.execute(_UNMATCHED, {"make": make_key, "n": top_n})
    return [(r.example, r.vehicle_rows) for r in rows]


def main() -> int:
    with get_engine().connect() as conn:
        for rate in match_rates(conn):
            print(f"{rate.make:<18}{rate.vehicle_rows:>9}{rate.matched:>9}{rate.share:>8.0%}")
            for model, rows in unmatched_models(conn, rate.make, 8):
                print(f"    unmatched: {model} ({rows})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
