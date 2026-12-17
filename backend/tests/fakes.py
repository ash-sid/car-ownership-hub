"""Test doubles and worker helpers shared by the alert tests."""

import threading
import time
from email.message import EmailMessage

from sqlalchemy import Engine, update

from carhub.models import Job
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Worker


class FakeSender:
    """Records messages instead of sending them; can be told to fail or be slow."""

    def __init__(self, *, fail: int = 0, delay: float = 0.0) -> None:
        self.sent: list[EmailMessage] = []
        self.fail = fail
        self.delay = delay
        self._lock = threading.Lock()

    def send(self, message: EmailMessage) -> None:
        time.sleep(self.delay)
        with self._lock:
            if self.fail:
                self.fail -= 1
                raise ConnectionRefusedError("mail server down")
            self.sent.append(message)


def drain(engine: Engine, sender: object, worker_id: str = "w1") -> int:
    """Run due jobs until none are left. Returns how many ran."""
    worker = Worker(engine, default_handlers(sender), worker_id=worker_id)  # type: ignore[arg-type]
    ran = 0
    while worker.run_once():
        ran += 1
    return ran


def requeue_all(engine: Engine) -> None:
    """Make every job runnable again, as if the queue had been replayed."""
    with engine.begin() as conn:
        conn.execute(
            update(Job).values(status="queued", run_after=Job.created_at, finished_at=None)
        )
