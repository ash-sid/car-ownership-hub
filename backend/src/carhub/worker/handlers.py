"""Job handlers by job type."""

from datetime import timedelta

from carhub.pipeline.registry import PIPELINES
from carhub.worker.runner import Handler, JobContext, PermanentJobError


class InvalidJobError(PermanentJobError):
    """The job's payload doesn't describe work this handler can do."""


def run_ingest(ctx: JobContext) -> None:
    """Run one ingest pipeline. Payload: ``{"pipeline": "<name>"}``.

    Pipelines upsert full dumps, so running one twice is harmless.
    """
    name = ctx.job.payload.get("pipeline")
    if name not in PIPELINES:
        raise InvalidJobError(f"Unknown pipeline {name!r}")
    PIPELINES[name](ctx.engine, None)


def default_handlers() -> dict[str, Handler]:
    return {
        # The complaints file is several hundred MB; allow plenty of time.
        "ingest": Handler(run_ingest, lease=timedelta(hours=2)),
    }
