"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from pathlib import Path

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

    # Background worker.
    worker_poll_seconds: float = 2.0
    # Run the recall and complaint ingests on a schedule (daily / weekly).
    scheduled_ingest: bool = False

    # Signing key for access tokens. Required to run the API; at least 32 characters.
    auth_secret: SecretStr | None = None
    access_token_minutes: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
