"""Command-line entry point for the ingest pipelines.

Usage::

    python -m carhub.pipeline model-aliases [--file PATH]
    python -m carhub.pipeline nhtsa-communications [--file PATH]
    python -m carhub.pipeline nhtsa-complaints [--file PATH]
    python -m carhub.pipeline nhtsa-recalls [--file PATH]
    python -m carhub.pipeline tc-recalls [--file PATH]
"""

import argparse
import logging
import sys
from pathlib import Path

from carhub.db import get_engine
from carhub.pipeline.registry import PIPELINES

log = logging.getLogger("carhub.pipeline")

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m carhub.pipeline", description=__doc__)
    parser.add_argument("pipeline", choices=sorted(PIPELINES))
    parser.add_argument(
        "--file",
        type=Path,
        help="Use a local file instead of downloading the latest one.",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)
    try:
        stats = PIPELINES[args.pipeline](get_engine(), args.file)
    except Exception:
        log.exception("Pipeline %s failed", args.pipeline)
        return 1
    print(
        f"run {stats.run_id}: read={stats.rows_read} inserted={stats.rows_inserted} "
        f"updated={stats.rows_updated} skipped={stats.rows_skipped}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
