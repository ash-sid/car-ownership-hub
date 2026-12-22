"""Account registration and login."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from carhub.api.deps import CurrentUser
from carhub.db import get_session
from carhub.ratelimit import LOGIN, REGISTER, limit
from carhub.schemas.auth import (
    EmailPreferences,
    EmailPreferencesPatch,
    RegisterIn,
    TokenOut,
    UserOut,
)
from carhub.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit(REGISTER))],
    responses={409: {"description": "Email already registered"}},
)
def register(body: RegisterIn, session: Annotated[Session, Depends(get_session)]) -> UserOut:
    """Create an account with an email and a password of 8-128 characters."""
    try:
        user = auth.register(session, body.email, body.password)
    except auth.EmailTakenError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered.") from exc
    return UserOut.model_validate(user)


@router.post(
    "/token",
    dependencies=[Depends(limit(LOGIN))],
    responses={401: {"description": "Wrong email or password"}},
)
def token(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[Session, Depends(get_session)],
) -> TokenOut:
    """Log in (OAuth2 password flow: send the email as ``username``) for a bearer token."""
    user = auth.authenticate(session, form.username, form.password)
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Wrong email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access = auth.create_access_token(user.id)
    return TokenOut(access_token=access.token, expires_at=access.expires_at)


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    """The logged-in account."""
    return UserOut.model_validate(user)


@router.get("/me/email-preferences")
def get_email_preferences(user: CurrentUser) -> EmailPreferences:
    """Which emails this account receives. All are on until changed."""
    return EmailPreferences.model_validate(user)


@router.patch("/me/email-preferences")
def patch_email_preferences(
    body: EmailPreferencesPatch,
    user: CurrentUser,
    session: Annotated[Session, Depends(get_session)],
) -> EmailPreferences:
    """Change some of the switches. ``emails_enabled`` turns every kind off at once."""
    changes = body.model_dump(exclude_none=True)
    return EmailPreferences.model_validate(auth.update_email_preferences(session, user, changes))
