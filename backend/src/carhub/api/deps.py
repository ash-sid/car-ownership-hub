"""Shared FastAPI dependencies."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from carhub.db import get_session
from carhub.models import User
from carhub.services import auth
from carhub.services.vin import VinDecoder

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


def get_vin_decoder(request: Request) -> VinDecoder:
    """The app-wide vPIC client, created at startup (see ``create_app``)."""
    decoder: VinDecoder = request.app.state.vin_decoder
    return decoder


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: Annotated[Session, Depends(get_session)],
) -> User:
    """The user the bearer token was issued to. 401 if the token is bad or stale."""
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Invalid or expired token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = auth.user_id_from_token(token)
    except auth.InvalidTokenError as exc:
        raise unauthorized from exc
    user = session.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_today() -> date:
    """Today's date; a dependency so tests can fix the day."""
    return date.today()


Today = Annotated[date, Depends(get_today)]


def latest_entry_date(today: date) -> date:
    """The latest date an owner may record something on.

    ``today`` is the server's UTC date, and the owner's own date can be a day ahead of
    it (anywhere east of Greenwich in the early hours). Without the extra day, they
    could not log what they did "today".
    """
    return today + timedelta(days=1)
