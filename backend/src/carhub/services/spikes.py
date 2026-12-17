"""Complaint spike detection: an early warning before any recall exists.

For each make, model, model year and system (the top-level component), count the
complaints NHTSA received in the last finished calendar month and compare that with
the 12 months before it. Flag the month if the count is at least
:data:`MIN_SPIKE_COUNT` and above the mean plus :data:`SIGMAS` standard deviations of
those 12 months (a month with no complaints counts as 0). The minimum keeps tiny
numbers, where the deviation is often 0, from being flagged.

Only finished months are checked, because the complaints file is refreshed weekly
and a month in progress would look low. A complaint that names several components is
counted once per system (by its ODI number).
"""

from datetime import date

from sqlalchemy import Connection, text

from carhub.services.maintenance import add_months

MIN_SPIKE_COUNT = 5
SIGMAS = 3
BASELINE_MONTHS = 12
LIMITED_HISTORY_MONTHS = 6
LIMITED_HISTORY_NOTE = (
    "New model year with limited complaint history, so this may partly reflect more cars "
    "on the road."
)


def last_finished_month(today: date) -> date:
    """The first day of the calendar month before ``today``'s."""
    return add_months(today.replace(day=1), -1)


# Reads only the 13 months involved, through the index on received_date (about 0.4 s
# on the full 2.2 M-row table). limited_history looks up each flagged model year's
# first complaint through the vehicle lookup index.
_DETECT = text(
    """
    WITH params AS (
        SELECT CAST(:period AS date) AS period,
               CAST(:period AS date) - make_interval(months => :baseline) AS since
    ),
    monthly AS (
        SELECT c.make_key, c.model_key, c.model_year,
               split_part(coalesce(c.component, 'UNKNOWN OR OTHER'), ':', 1) AS system,
               CAST(date_trunc('month', c.received_date) AS date) AS month,
               count(DISTINCT coalesce(c.odi_number, c.cmplid)) AS n
        FROM complaints c, params p
        WHERE c.received_date >= p.since
          AND c.received_date < p.period + make_interval(months => 1)
        GROUP BY 1, 2, 3, 4, 5
    ),
    stats AS (
        SELECT m.make_key, m.model_key, m.model_year, m.system,
               coalesce(sum(m.n) FILTER (WHERE m.month = p.period), 0) AS count,
               coalesce(sum(m.n) FILTER (WHERE m.month < p.period), 0)
                   / CAST(:baseline AS numeric) AS mean,
               coalesce(sum(m.n * m.n) FILTER (WHERE m.month < p.period), 0)
                   / CAST(:baseline AS numeric) AS mean_sq
        FROM monthly m, params p
        GROUP BY 1, 2, 3, 4
    ),
    flagged AS (
        SELECT s.*, sqrt(greatest(s.mean_sq - s.mean * s.mean, 0)) AS std
        FROM stats s
        WHERE s.count >= :min_count
    )
    INSERT INTO complaint_spikes (
        make_key, model_key, model_year, system, period, count,
        baseline_mean, baseline_std, limited_history
    )
    SELECT f.make_key, f.model_key, f.model_year, f.system, p.period, f.count,
           f.mean, f.std,
           (SELECT min(c.received_date) FROM complaints c
            WHERE c.make_key = f.make_key AND c.model_key = f.model_key
              AND c.model_year = f.model_year)
               > p.period - make_interval(months => :limited_months)
    FROM flagged f, params p
    WHERE f.count > f.mean + :sigmas * f.std
    ON CONFLICT (make_key, model_key, model_year, system, period) DO NOTHING
    RETURNING id
    """
)


def detect_spikes(conn: Connection, period: date) -> list[int]:
    """Store the spikes of the month starting ``period``, in the caller's transaction.

    Spikes already stored for that month are left alone, so rerunning is harmless.
    Returns the ids of new spikes.
    """
    return list(
        conn.execute(
            _DETECT,
            {
                "period": period,
                "baseline": BASELINE_MONTHS,
                "min_count": MIN_SPIKE_COUNT,
                "sigmas": SIGMAS,
                "limited_months": LIMITED_HISTORY_MONTHS,
            },
        ).scalars()
    )
