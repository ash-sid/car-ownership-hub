"""A full load whose row count collapses is refused before anything is written."""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Complaint, IngestionRun, Recall
from carhub.pipeline import tc_recalls
from carhub.pipeline.errors import IngestError
from carhub.pipeline.nhtsa_complaints import ComplaintRow, load_complaints
from carhub.pipeline.recalls import RecallRow, load_recalls
from carhub.pipeline.runs import track_run

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "tc_recalls_sample.csv"


def _previous_run(
    engine: Engine, source: str, rows_read: int, *, status: str = "succeeded", skipped: int = 0
) -> None:
    with Session(engine) as session, session.begin():
        session.add(
            IngestionRun(source=source, status=status, rows_read=rows_read, rows_skipped=skipped)
        )


def _recall_rows(count: int) -> Iterator[RecallRow]:
    for i in range(count):
        yield RecallRow(campaign_number=f"C{i}", make="HONDA", model="CIVIC", model_year=2020)


def _complaint_rows(count: int) -> Iterator[ComplaintRow]:
    for i in range(count):
        yield ComplaintRow(
            cmplid=f"{i}",
            odi_number=f"{i}",
            make="HONDA",
            model="CIVIC",
            model_year=2020,
            component="BRAKES",
            miles=None,
            fail_date=None,
            received_date=date(2020, 1, 1),
            crash=False,
            fire=False,
            injured=0,
            deaths=0,
            description=None,
        )


def _load_recalls(engine: Engine, count: int, *, full_load: bool = True) -> None:
    with track_run(engine, "tc_recalls") as stats, engine.begin() as conn:
        load_recalls(conn, "TC", _recall_rows(count), stats, full_load=full_load)


def _load_complaints(engine: Engine, count: int, *, full_load: bool = True) -> None:
    with track_run(engine, "nhtsa_complaints") as stats, engine.begin() as conn:
        load_complaints(conn, _complaint_rows(count), stats, full_load=full_load)


def test_recall_drop_below_ratio_aborts_and_leaves_data(engine: Engine, session: Session) -> None:
    _load_recalls(engine, 10)
    _previous_run(engine, "tc_recalls", 100)

    with pytest.raises(IngestError, match=r"Source has 89 rows.*previous run had 100"):
        _load_recalls(engine, 89)

    assert session.scalar(select(func.count()).select_from(Recall)) == 10
    failed = session.scalars(select(IngestionRun).where(IngestionRun.status == "failed")).all()
    assert [r.source for r in failed] == ["tc_recalls"]
    assert "89" in (failed[0].error or "")


def test_recalls_exactly_at_ratio_pass(engine: Engine, session: Session) -> None:
    _previous_run(engine, "tc_recalls", 100)
    _load_recalls(engine, 90)
    assert session.scalar(select(func.count()).select_from(Recall)) == 90


def test_skipped_rows_do_not_count_toward_the_previous_total(
    engine: Engine, session: Session
) -> None:
    _previous_run(engine, "tc_recalls", 120, skipped=20)  # 100 staged last time
    with pytest.raises(IngestError):
        _load_recalls(engine, 80)


def test_a_small_file_run_in_between_does_not_lower_the_bar(
    engine: Engine, session: Session
) -> None:
    _previous_run(engine, "tc_recalls", 100)
    _previous_run(engine, "tc_recalls", 5)  # someone loaded a small window by hand
    with pytest.raises(IngestError, match="previous run had 100"):
        _load_recalls(engine, 50)


def test_first_ever_run_passes(engine: Engine, session: Session) -> None:
    _load_recalls(engine, 5)
    assert session.scalar(select(func.count()).select_from(Recall)) == 5


def test_failed_and_other_source_runs_are_ignored(engine: Engine, session: Session) -> None:
    _previous_run(engine, "tc_recalls", 1000, status="failed")
    _previous_run(engine, "nhtsa_recalls", 1000)
    _load_recalls(engine, 5)
    assert session.scalar(select(func.count()).select_from(Recall)) == 5


def test_file_runs_skip_the_guard(engine: Engine, session: Session) -> None:
    _previous_run(engine, "tc_recalls", 100_000)
    tc_recalls.run(engine, FIXTURE)
    assert session.scalar(select(func.count()).select_from(Recall)) == 4


def test_non_full_loads_skip_the_guard(engine: Engine, session: Session) -> None:
    _previous_run(engine, "tc_recalls", 100)
    _load_recalls(engine, 5, full_load=False)
    assert session.scalar(select(func.count()).select_from(Recall)) == 5


def test_complaints_allow_a_drop_to_80_percent(engine: Engine, session: Session) -> None:
    _previous_run(engine, "nhtsa_complaints", 100)
    _load_complaints(engine, 80)
    assert session.scalar(select(func.count()).select_from(Complaint)) == 80


def test_complaints_below_80_percent_abort(engine: Engine, session: Session) -> None:
    _previous_run(engine, "nhtsa_complaints", 100)
    with pytest.raises(IngestError, match="Source has 79 rows"):
        _load_complaints(engine, 79)
    assert session.scalar(select(func.count()).select_from(Complaint)) == 0
