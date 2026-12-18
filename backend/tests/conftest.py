"""Test fixtures. Tests run against a real Postgres database named *_test."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import redis
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url, text
from sqlalchemy.orm import Session

from carhub.cache import get_cache
from carhub.config import Settings, get_settings
from carhub.db import get_engine, get_sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent

# A fixed signing key so tests never depend on the developer's .env.
os.environ["AUTH_SECRET"] = "test-secret-" + "x" * 40


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL") or Settings().test_database_url
    if not url:
        raise RuntimeError("Set TEST_DATABASE_URL to run the tests (see .env.example).")
    database = make_url(url).database or ""
    if not database.endswith("_test"):
        raise RuntimeError(f"Refusing to run tests against {database!r}: name must end in _test.")
    return url


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[Engine]:
    """Point the app at the test database and rebuild the schema from migrations."""
    url = _test_database_url()
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    engine = get_engine()
    yield engine
    engine.dispose()


def _test_redis_url() -> str:
    url = (
        os.environ.get("TEST_REDIS_URL") or Settings().test_redis_url or "redis://localhost:6379/15"
    )
    if not url.endswith("/15"):
        raise RuntimeError(f"Refusing to flush {url!r}: tests must use Redis database 15.")
    return url


@pytest.fixture(scope="session", autouse=True)
def _redis() -> None:
    """Point the app at Redis database 15, which tests flush after each test."""
    os.environ["REDIS_URL"] = _test_redis_url()
    get_settings.cache_clear()
    get_cache.cache_clear()


@pytest.fixture(autouse=True)
def _clean_redis(_redis: None) -> Iterator[None]:
    client = redis.Redis.from_url(_test_redis_url())
    client.flushdb()
    yield
    client.flushdb()


@pytest.fixture(autouse=True)
def _clean_tables(_database: Engine) -> Iterator[None]:
    yield
    with _database.begin() as conn:
        tables = conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).scalars()
        names = ", ".join(f'"{name}"' for name in tables)
        if names:
            conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def engine(_database: Engine) -> Engine:
    return _database


@pytest.fixture
def session(_database: Engine) -> Iterator[Session]:
    with get_sessionmaker()() as s:
        yield s


@pytest.fixture
def client() -> Iterator[TestClient]:
    from carhub.api.main import create_app

    with TestClient(create_app()) as c:
        yield c
