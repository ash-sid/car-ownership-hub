"""Streaming file downloads."""

import logging
from pathlib import Path

import httpx

from carhub.config import get_settings

log = logging.getLogger(__name__)

_CHUNK_SIZE = 1024 * 1024
_USER_AGENT = "carhub-ingest/0.1 (+https://github.com/ash-sid/car-ownership-hub)"


def download(url: str, dest: Path, *, client: httpx.Client | None = None) -> Path:
    """Download ``url`` to ``dest``.

    Writes to a temporary file first and renames it on success, so an interrupted
    download never leaves a truncated file where a complete one is expected.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".part")
    owns_client = client is None
    http = client or httpx.Client(
        timeout=get_settings().http_timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT},
    )
    try:
        log.info("Downloading %s", url)
        with http.stream("GET", url) as response:
            response.raise_for_status()
            with partial.open("wb") as fh:
                for chunk in response.iter_bytes(_CHUNK_SIZE):
                    fh.write(chunk)
        partial.replace(dest)
    finally:
        if owns_client:
            http.close()
        partial.unlink(missing_ok=True)
    log.info("Saved %s (%d bytes)", dest, dest.stat().st_size)
    return dest
