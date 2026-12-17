"""Command-line entry point for the background worker.

Usage::

    python -m carhub.worker run                  # work until stopped (Ctrl+C / SIGTERM)
    python -m carhub.worker enqueue TYPE [--payload JSON]
    python -m carhub.worker ingest PIPELINE      # queue an ingest to run now
    python -m carhub.worker backfill-spikes [--months N]  # past spikes, no emails
"""

import argparse
import json
import logging
import signal
import sys
import threading
from datetime import date
from types import FrameType

from carhub.config import get_settings
from carhub.db import get_engine
from carhub.pipeline.registry import PIPELINES
from carhub.services import spikes
from carhub.services.email import SmtpEmailSender
from carhub.worker import queue
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Worker
from carhub.worker.schedule import ALERT_SCHEDULE, INGEST_SCHEDULE

log = logging.getLogger("carhub.worker")

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _run() -> int:
    settings = get_settings()
    worker = Worker(
        get_engine(),
        default_handlers(SmtpEmailSender(settings)),
        schedule=ALERT_SCHEDULE + (INGEST_SCHEDULE if settings.scheduled_ingest else ()),
        poll_interval=settings.worker_poll_seconds,
    )
    if not settings.scheduled_ingest:
        log.info("Scheduled ingest is off (set SCHEDULED_INGEST=true to turn it on)")
    stop = threading.Event()

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        log.info("Received %s; stopping after the current job", signal.Signals(signum).name)
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    worker.run(stop)
    return 0


def _enqueue(job_type: str, payload: dict[str, object]) -> int:
    with get_engine().begin() as conn:
        job_id = queue.enqueue(conn, job_type, payload)
    print(f"queued job {job_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m carhub.worker", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="Run jobs until stopped.")
    enqueue = commands.add_parser("enqueue", help="Queue a job.")
    enqueue.add_argument("type", choices=sorted(default_handlers(SmtpEmailSender())))
    enqueue.add_argument("--payload", type=json.loads, default={}, help="JSON object.")
    ingest = commands.add_parser("ingest", help="Queue an ingest pipeline to run now.")
    ingest.add_argument("pipeline", choices=sorted(PIPELINES))
    backfill = commands.add_parser(
        "backfill-spikes",
        help="Store complaint spikes of earlier months, without emailing anyone.",
    )
    backfill.add_argument("--months", type=int, default=12, help="Months to go back (default 12).")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)
    if args.command == "run":
        return _run()
    if args.command == "enqueue":
        if not isinstance(args.payload, dict):
            parser.error("--payload must be a JSON object")
        return _enqueue(args.type, args.payload)
    if args.command == "backfill-spikes":
        stored = spikes.backfill_spikes(get_engine(), date.today(), args.months)
        print(f"stored {stored} spikes")
        return 0
    return _enqueue("ingest", {"pipeline": args.pipeline})


if __name__ == "__main__":
    sys.exit(main())
