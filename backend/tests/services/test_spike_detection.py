"""Monthly complaint spikes: this month's count against the 12 months before it."""

from datetime import date

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from carhub.models import Complaint, ComplaintSpike
from carhub.services import spikes
from carhub.services.maintenance import add_months
from tests.factories import make_complaint

PERIOD = date(2026, 11, 1)


def complaint(
    system: str = "ENGINE",
    received: date = PERIOD,
    *,
    odi: str | None = None,
    year: int = 2024,
) -> Complaint:
    return make_complaint(system, received, odi=odi, year=year)


def add(session: Session, *rows: Complaint) -> None:
    session.add_all(rows)
    session.commit()


def month_before(months: int, day: int = 10) -> date:
    return add_months(PERIOD, -months).replace(day=day)


def detect(engine: Engine, period: date = PERIOD) -> list[int]:
    with engine.begin() as conn:
        return spikes.detect_spikes(conn, period)


def stored(session: Session) -> list[ComplaintSpike]:
    session.expire_all()
    return list(session.scalars(select(ComplaintSpike).order_by(ComplaintSpike.id)))


def test_last_finished_month() -> None:
    assert spikes.last_finished_month(date(2026, 12, 16)) == date(2026, 11, 1)
    assert spikes.last_finished_month(date(2027, 1, 1)) == date(2026, 12, 1)


def test_flags_month_above_baseline(engine: Engine, session: Session) -> None:
    add(session, *(complaint(received=month_before(m)) for m in range(1, 13)))
    add(session, *(complaint() for _ in range(6)))

    [spike_id] = detect(engine)

    [spike] = stored(session)
    assert spike.id == spike_id
    assert (spike.make_key, spike.model_key, spike.model_year) == ("HONDA", "ODYSSEY", 2024)
    assert (spike.system, spike.period, spike.count) == ("ENGINE", PERIOD, 6)
    assert spike.baseline_mean == pytest.approx(1.0)
    assert spike.baseline_std == pytest.approx(0.0)
    assert spike.limited_history is False


def test_below_minimum_count_not_flagged(engine: Engine, session: Session) -> None:
    add(session, complaint(received=month_before(9)), *(complaint() for _ in range(4)))
    assert detect(engine) == []


def test_within_three_sigma_not_flagged(engine: Engine, session: Session) -> None:
    # Alternating 0 and 4 a month: mean 2, sd 2, so the limit is 8.
    add(session, *(complaint(received=month_before(m)) for m in range(1, 13, 2) for _ in range(4)))
    add(session, *(complaint() for _ in range(8)))
    assert detect(engine) == []


def test_missing_months_count_as_zero(engine: Engine, session: Session) -> None:
    # Six months of 4 and six with none: mean 2, sd 2. 9 is above 2 + 3 * 2.
    add(session, *(complaint(received=month_before(m)) for m in range(1, 7) for _ in range(4)))
    add(session, *(complaint() for _ in range(9)))
    assert len(detect(engine)) == 1
    [spike] = stored(session)
    assert (spike.count, spike.baseline_mean, spike.baseline_std) == (9, 2.0, 2.0)


def test_older_complaints_outside_baseline_ignored(engine: Engine, session: Session) -> None:
    add(session, *(complaint(received=month_before(13)) for _ in range(50)))
    add(session, *(complaint() for _ in range(5)))
    assert len(detect(engine)) == 1
    assert stored(session)[0].baseline_mean == 0.0


def test_counts_distinct_odi_by_top_level_system(engine: Engine, session: Session) -> None:
    for n in range(5):
        odi = f"MULTI{n}"
        add(session, complaint("ENGINE AND ENGINE COOLING:COOLING SYSTEM", odi=odi))
        add(session, complaint("ENGINE AND ENGINE COOLING", odi=odi))
    detect(engine)
    [spike] = stored(session)
    assert (spike.system, spike.count) == ("ENGINE AND ENGINE COOLING", 5)


def test_groups_by_model_year(engine: Engine, session: Session) -> None:
    add(
        session,
        *(complaint(year=2024) for _ in range(3)),
        *(complaint(year=2025) for _ in range(3)),
    )
    assert detect(engine) == []


@pytest.mark.parametrize(
    ("first_complaint", "limited"),
    [(date(2026, 7, 15), True), (date(2026, 5, 1), False), (date(2026, 2, 1), False)],
)
def test_limited_history_flag(
    engine: Engine, session: Session, first_complaint: date, limited: bool
) -> None:
    add(session, complaint("STEERING", received=first_complaint))
    add(session, *(complaint() for _ in range(5)))
    detect(engine)
    [spike] = stored(session)
    assert spike.limited_history is limited


def test_rerun_same_period_inserts_nothing(engine: Engine, session: Session) -> None:
    add(session, *(complaint() for _ in range(5)))
    assert len(detect(engine)) == 1
    assert detect(engine) == []
    assert len(stored(session)) == 1


def test_later_complaints_refresh_a_stored_spike_without_a_new_alert(
    engine: Engine, session: Session
) -> None:
    add(session, *(complaint() for _ in range(5)))
    [spike_id] = detect(engine)

    add(session, *(complaint() for _ in range(3)))
    assert detect(engine) == []

    [spike] = stored(session)
    assert (spike.id, spike.count) == (spike_id, 8)
