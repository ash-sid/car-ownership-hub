"""Password hashing and access tokens.

Hashing uses argon2id through ``pwdlib``; tokens are HS256 JWTs through ``PyJWT``.
No cryptography is implemented here.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from carhub.config import get_settings
from carhub.models import User

MIN_SECRET_LENGTH = 32
_ALGORITHM = "HS256"
_password_hash = PasswordHash.recommended()
# Verified against when the email is unknown, so a login attempt takes the same time
# whether or not the account exists.
_DUMMY_HASH = _password_hash.hash("timing-equalizer")


class AuthConfigError(RuntimeError):
    """AUTH_SECRET is missing or too short."""


class InvalidTokenError(Exception):
    """The token is malformed, expired, or wasn't signed by us."""


class EmailTakenError(Exception):
    """An account with this email already exists."""


@dataclass(frozen=True, slots=True)
class AccessToken:
    token: str
    expires_at: datetime


def _secret() -> str:
    secret = get_settings().auth_secret
    if secret is None or len(secret.get_secret_value()) < MIN_SECRET_LENGTH:
        raise AuthConfigError(f"Set AUTH_SECRET to a random string of {MIN_SECRET_LENGTH}+ chars.")
    return secret.get_secret_value()


def check_config() -> None:
    """Fail fast at startup if auth can't work."""
    _secret()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def register(session: Session, email: str, password: str) -> User:
    """Create an account. Raises :class:`EmailTakenError` if the email is in use."""
    email = normalize_email(email)
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise EmailTakenError(email)
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        # A concurrent sign-up for the same email committed first.
        session.rollback()
        raise EmailTakenError(email) from exc
    return user


def authenticate(session: Session, email: str, password: str) -> User | None:
    """Return the user if the credentials are right, else None.

    Rehashes the stored password if the hashing parameters have been strengthened
    since it was saved.
    """
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return None
    valid, new_hash = _password_hash.verify_and_update(password, user.password_hash)
    if not valid:
        return None
    if new_hash is not None:
        user.password_hash = new_hash
        session.commit()
    return user


def create_access_token(user_id: int, *, now: datetime | None = None) -> AccessToken:
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(minutes=get_settings().access_token_minutes)
    token = jwt.encode(
        {"sub": str(user_id), "iat": issued, "exp": expires}, _secret(), algorithm=_ALGORITHM
    )
    return AccessToken(token=token, expires_at=expires)


def user_id_from_token(token: str) -> int:
    """Validate a token and return the user id it was issued for."""
    try:
        claims = jwt.decode(
            token, _secret(), algorithms=[_ALGORITHM], options={"require": ["sub", "exp", "iat"]}
        )
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise InvalidTokenError(str(exc)) from exc


EmailKind = Literal["recalls", "reminders", "spikes"]


def wants_email(user: User, kind: EmailKind) -> bool:
    """Whether ``user`` has this kind of email switched on (the master switch wins)."""
    return user.emails_enabled and bool(getattr(user, f"email_{kind}"))


def update_email_preferences(session: Session, user: User, changes: dict[str, bool]) -> User:
    """Apply the preferences that were sent and commit."""
    for name, value in changes.items():
        setattr(user, name, value)
    session.commit()
    return user
