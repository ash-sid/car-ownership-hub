"""Public totals for the home page."""

import time
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from carhub.db import get_session

router = APIRouter(tags=["stats"])

_TTL_SECONDS = 600
_cached: tuple[float, "StatsResponse"] | None = None


class StatsResponse(BaseModel):
    recalls: int
    complaints: int


@router.get("/stats")
def stats(session: Annotated[Session, Depends(get_session)]) -> StatsResponse:
    """How many recalls and owner complaints are loaded.

    Counting a couple of million complaints takes a moment, so the answer is
    kept for ten minutes in this process.
    """
    global _cached
    now = time.monotonic()
    if _cached is not None and now - _cached[0] < _TTL_SECONDS:
        return _cached[1]
    result = StatsResponse(
        recalls=session.execute(text("SELECT count(*) FROM recalls")).scalar_one(),
        complaints=session.execute(text("SELECT count(*) FROM complaints")).scalar_one(),
    )
    _cached = (now, result)
    return result


def reset_cache() -> None:
    """Forget the kept answer (used by tests)."""
    global _cached
    _cached = None
