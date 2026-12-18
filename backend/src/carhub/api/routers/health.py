"""Liveness and readiness checks."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from carhub.cache import get_cache
from carhub.db import get_session

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable"]
    cache: Literal["ok", "unavailable"]


@router.get("/health")
def health(response: Response, session: Annotated[Session, Depends(get_session)]) -> HealthResponse:
    """Report whether the API can reach the database and Redis.

    Returns 503 if the database is down. Redis is optional (the API only gets slower
    without it), so an unreachable cache is reported but still returns 200.
    """
    cache: Literal["ok", "unavailable"] = "ok" if get_cache().ping() else "unavailable"
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(status="degraded", database="unavailable", cache=cache)
    return HealthResponse(status="ok", database="ok", cache=cache)
