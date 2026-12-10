from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from carhub.models import Complaint
from carhub.pipeline import aliases, nhtsa_complaints
from carhub.pipeline.parsing import SkipCounter

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "nhtsa_complaints_sample.txt"


def _parse(path: Path) -> tuple[list[nhtsa_complaints.ComplaintRow], SkipCounter]:
    skipped = SkipCounter()
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(nhtsa_complaints.parse(fh, skipped))
    return rows, skipped


@pytest.mark.parametrize(
    ("miles", "km"), [(None, None), (0, 0), (1, 2), (30000, 48280), (100000, 160934)]
)
def test_miles_to_km(miles: int | None, km: int | None) -> None:
    assert nhtsa_complaints.miles_to_km(miles) == km


def test_parse_maps_fields_and_skips_non_vehicle_and_unknown_year() -> None:
    rows, skipped = _parse(FIXTURE)

    assert [r.cmplid for r in rows] == ["1001", "1002", "1003", "1006"]
    assert skipped.reasons == {"not a vehicle complaint": 1, "unknown model year": 1}

    first = rows[0]
    assert first.odi_number == "11000001"
    assert (first.make, first.model, first.model_year) == ("HONDA", "CR-V", 2017)
    assert first.component == "ENGINE"
    assert (first.miles, first.km) == (30000, 48280)
    assert first.fail_date == date(2023, 1, 5)
    assert first.received_date == date(2023, 1, 10)
    assert (first.crash, first.fire, first.injured, first.deaths) == (True, False, 1, 0)
    assert first.description == "IT FAILED."


def test_zero_and_implausible_mileage_are_unknown() -> None:
    rows, _ = _parse(FIXTURE)
    by_id = {r.cmplid: r for r in rows}
    assert by_id["1002"].miles is None  # published as 0 since the 2021 format change
    assert by_id["1003"].miles is None  # 9,999,999 miles
    assert by_id["1003"].km is None


def test_parse_accepts_pre_2007_twenty_field_lines() -> None:
    rows, _ = _parse(FIXTURE)
    old = next(r for r in rows if r.cmplid == "1006")
    assert (old.make, old.model, old.model_year, old.component) == ("FORD", "F-150", 1998, "BRAKES")
    assert (old.crash, old.fire, old.injured, old.deaths) == (None, None, None, None)


def test_run_loads_complaints_and_is_idempotent(engine: Engine, session: Session) -> None:
    first = nhtsa_complaints.run(engine, FIXTURE)
    second = nhtsa_complaints.run(engine, FIXTURE)

    assert (first.rows_read, first.rows_inserted, first.rows_skipped) == (6, 4, 2)
    assert (second.rows_inserted, second.rows_updated) == (0, 0)

    crv = session.scalars(select(Complaint).where(Complaint.cmplid == "1001")).one()
    assert (crv.make_key, crv.model_key, crv.km) == ("HONDA", "CRV", 48280)


def test_changed_complaint_is_updated(engine: Engine, session: Session, tmp_path: Path) -> None:
    nhtsa_complaints.run(engine, FIXTURE)
    changed = tmp_path / "changed.txt"
    changed.write_bytes(FIXTURE.read_bytes().replace(b"ELECTRICAL SYSTEM", b"STEERING"))

    stats = nhtsa_complaints.run(engine, changed)

    assert (stats.rows_inserted, stats.rows_updated) == (0, 1)
    row = session.scalars(select(Complaint).where(Complaint.cmplid == "1002")).one()
    assert row.component == "STEERING"


def test_alias_reload_rekeys_complaints(engine: Engine, session: Session, tmp_path: Path) -> None:
    nhtsa_complaints.run(engine, FIXTURE)
    alias_file = tmp_path / "aliases.csv"
    alias_file.write_text(
        "make,model,canonical_make,canonical_model\nHONDA,CR-V,HONDA,CR-V EXAMPLE\n"
    )

    stats = aliases.run(engine, alias_file)

    assert stats.rows_updated == 3
    keys = session.execute(
        text("SELECT DISTINCT model_key FROM complaints WHERE make_key = 'HONDA'")
    ).scalars()
    assert list(keys) == ["CRVEXAMPLE"]
