"""Bulk-loading parsed rows into a temporary staging table with ``COPY``."""

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from sqlalchemy import Connection, text


def copy_into_staging[T](
    conn: Connection,
    create_sql: str,
    table: str,
    columns: Sequence[str],
    rows: Iterable[T],
    to_tuple: Callable[[T], tuple[object, ...]],
) -> int:
    """Create a staging table with ``create_sql`` and ``COPY`` ``rows`` into it.

    Runs on the caller's connection and transaction. Returns the number of rows copied.
    """
    conn.execute(text(create_sql))
    driver_conn: Any = conn.connection.driver_connection
    copied = 0
    with (
        driver_conn.cursor() as cur,
        cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy,
    ):
        for row in rows:
            copy.write_row(to_tuple(row))
            copied += 1
    return copied
