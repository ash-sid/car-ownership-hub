from pathlib import Path

import httpx
import pytest

from carhub.pipeline.download import download


def test_download_writes_file_atomically(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda _request: httpx.Response(200, content=b"a,b\n1,2\n"))
    dest = tmp_path / "nested" / "file.csv"

    with httpx.Client(transport=transport) as client:
        result = download("https://example.test/file.csv", dest, client=client)

    assert result == dest
    assert dest.read_bytes() == b"a,b\n1,2\n"
    assert not dest.with_name("file.csv.part").exists()


def test_failed_download_leaves_no_partial_file(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda _request: httpx.Response(404))
    dest = tmp_path / "file.csv"

    with httpx.Client(transport=transport) as client, pytest.raises(httpx.HTTPStatusError):
        download("https://example.test/missing.csv", dest, client=client)

    assert not dest.exists()
    assert not dest.with_name("file.csv.part").exists()
