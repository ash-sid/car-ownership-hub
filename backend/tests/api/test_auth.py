from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from carhub.config import get_settings
from carhub.models import User
from carhub.services import auth

PASSWORD = "correct horse battery"


def register(client: TestClient, email: str = "Owner@Example.com") -> dict[str, object]:
    response = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return dict(response.json())


def login(client: TestClient, email: str = "owner@example.com", password: str = PASSWORD) -> str:
    response = client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


def test_register_stores_lowercased_email_and_a_hash(client: TestClient, session: Session) -> None:
    body = register(client)

    assert body["email"] == "owner@example.com"
    user = session.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_register_rejects_duplicate_email_case_insensitively(client: TestClient) -> None:
    register(client)
    response = client.post(
        "/auth/register", json={"email": "OWNER@example.com", "password": PASSWORD}
    )
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 129},
    ],
)
def test_register_validates_input(client: TestClient, payload: dict[str, str]) -> None:
    assert client.post("/auth/register", json=payload).status_code == 422


def test_login_and_me(client: TestClient) -> None:
    register(client)
    token = login(client, email="OWNER@EXAMPLE.COM")

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["email"] == "owner@example.com"


@pytest.mark.parametrize(
    ("email", "password"),
    [("owner@example.com", "wrong password"), ("nobody@example.com", PASSWORD)],
)
def test_login_failures_look_the_same(client: TestClient, email: str, password: str) -> None:
    register(client)
    response = client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong email or password."


def test_me_requires_a_token(client: TestClient) -> None:
    response = client.get("/auth/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_expired_token_is_rejected(client: TestClient, session: Session) -> None:
    register(client)
    user_id = session.scalars(select(User.id)).one()
    old = datetime.now(UTC) - timedelta(minutes=get_settings().access_token_minutes + 1)
    token = auth.create_access_token(user_id, now=old).token

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_token_signed_with_another_key_is_rejected(client: TestClient, session: Session) -> None:
    register(client)
    user_id = session.scalars(select(User.id)).one()
    now = datetime.now(UTC)
    forged = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        "some-other-secret-that-is-long-enough-123",
        algorithm="HS256",
    )
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_token_for_deleted_user_is_rejected(client: TestClient, session: Session) -> None:
    register(client)
    token = login(client)
    session.delete(session.scalars(select(User)).one())
    session.commit()

    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_missing_secret_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SECRET", "too-short")
    get_settings.cache_clear()
    try:
        with pytest.raises(auth.AuthConfigError):
            auth.check_config()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_register_race_on_the_unique_index_is_a_conflict(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two sign-ups for one email can both pass the existence check; the unique index
    must still turn the loser into EmailTakenError, not a server error."""
    auth.register(session, "race@example.com", PASSWORD)
    # Simulate the other request having checked before this one committed.
    monkeypatch.setattr(Session, "scalar", lambda *_args, **_kwargs: None)

    with pytest.raises(auth.EmailTakenError):
        auth.register(session, "race@example.com", PASSWORD)
