"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Commands run from backend/, so also read the repo-root .env (later files win).
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://carhub:carhub@localhost:5432/carhub"
    data_dir: Path = Path("data")
    test_database_url: str | None = None
    http_timeout_seconds: float = 120.0
    vpic_base_url: str = "https://vpic.nhtsa.dot.gov/api"
    vpic_timeout_seconds: float = 10.0

    # Redis: cache and rate-limit counters. The app keeps working if it is unreachable.
    redis_url: str = "redis://localhost:6379/0"
    test_redis_url: str | None = None

    # Rate limiting on the API. Behind a proxy that sets the real client address in a
    # header (e.g. "CF-Connecting-IP"), name it here; it is ignored unless set.
    rate_limit_enabled: bool = True
    trusted_proxy_header: str | None = None

    # Where data-quality alerts go. Unset means they are only logged.
    alert_email: str | None = None

    # Background worker.
    worker_poll_seconds: float = 2.0
    # Run the recall and complaint ingests on a schedule (daily / weekly).
    scheduled_ingest: bool = False

    # Outgoing email. The defaults point at Mailpit (docker compose), which catches
    # every message instead of delivering it; see http://localhost:8025.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # "starttls" upgrades a plain connection; "ssl" connects with TLS (port 465).
    smtp_security: Literal["none", "starttls", "ssl"] = "none"
    smtp_timeout_seconds: float = 30.0
    mail_from: str = "Car Ownership Hub <alerts@carhub.localhost>"

    # Signing key for access tokens. Required to run the API; at least 32 characters.
    auth_secret: SecretStr | None = None
    access_token_minutes: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
