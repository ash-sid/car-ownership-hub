"""Opening downloaded source files."""

import io
import zipfile
from contextlib import ExitStack
from pathlib import Path
from typing import TextIO

from carhub.pipeline.errors import IngestError


def open_flat_file(stack: ExitStack, path: Path) -> TextIO:
    """Open the single .txt file inside a zip, or a plain text file, for streaming.

    The file is registered on ``stack`` and closed with it. Lines keep their original
    endings (``newline=""``) so the ``csv`` module sees exactly what was published.
    """
    if path.suffix.lower() != ".zip":
        return stack.enter_context(path.open(encoding="utf-8", errors="replace", newline=""))
    archive = stack.enter_context(zipfile.ZipFile(path))
    members = [name for name in archive.namelist() if name.lower().endswith(".txt")]
    if len(members) != 1:
        raise IngestError(f"Expected one .txt file in {path.name}, found {members}")
    binary = stack.enter_context(archive.open(members[0]))
    return stack.enter_context(
        io.TextIOWrapper(binary, encoding="utf-8", errors="replace", newline="")
    )
