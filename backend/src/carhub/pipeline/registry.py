"""The ingest pipelines by name, shared by the command line and the worker."""

from collections.abc import Callable
from pathlib import Path

from sqlalchemy import Engine

from carhub.pipeline import (
    aliases,
    nhtsa_communications,
    nhtsa_complaints,
    nhtsa_recalls,
    tc_recalls,
)
from carhub.pipeline.runs import RunStats

Pipeline = Callable[[Engine, Path | None], RunStats]

PIPELINES: dict[str, Pipeline] = {
    "model-aliases": aliases.run,
    "nhtsa-communications": nhtsa_communications.run,
    "nhtsa-complaints": nhtsa_complaints.run,
    "nhtsa-recalls": nhtsa_recalls.run,
    "tc-recalls": tc_recalls.run,
}
