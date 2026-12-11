"""Worker loop: claim -> run handler -> complete/fail, with heartbeats and graceful SIGTERM.

At-least-once: a handler may run more than once for the same op (crash, lost lease, or a
failure after its effect). Handlers get the fencing token in `Job` and must keep external
effects idempotent. The handler's DB writes and `complete()` commit in one transaction.
"""

import logging
import signal
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import FrameType
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from aegis.ops import queue
from aegis.ops.models import Operation

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    org_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempt: int
    fencing_token: int
    lease_lost: threading.Event = field(default_factory=threading.Event)


Handler = Callable[[Session, Job], dict[str, Any] | None]


def noop_handler(session: Session, job: Job) -> dict[str, Any]:
    """Test handler: sleeps `payload.sleep_s` seconds, raises if `payload.fail` is set."""
    time.sleep(float(job.payload.get("sleep_s", 0)))
    if job.payload.get("fail"):
        raise RuntimeError(str(job.payload["fail"]))
    return {"ok": True, "fencing_token": job.fencing_token}


class Worker:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        handlers: Mapping[str, Handler],
        *,
        worker_id: str | None = None,
        lease_s: float = 30.0,
        poll_s: float = 1.0,
    ) -> None:
        self.session_factory = session_factory
        self.handlers = dict(handlers)
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.lease_s = lease_s
        self.poll_s = poll_s
        self.stop_event = threading.Event()

    def run(self, install_signals: bool = True) -> None:
        """Loop until SIGTERM/SIGINT or `stop()`; the op in flight finishes first."""
        previous = self._install_signals() if install_signals else {}
        log.info("%s started, kinds=%s", self.worker_id, sorted(self.handlers))
        try:
            while not self.stop_event.is_set():
                if not self.run_once():
                    self.stop_event.wait(self.poll_s)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            log.info("%s stopped", self.worker_id)

    def stop(self, signum: int | None = None, _frame: FrameType | None = None) -> None:
        log.info("%s stopping (signal=%s)", self.worker_id, signum)
        self.stop_event.set()

    def _install_signals(self) -> dict[int, Any]:
        sigs = (signal.SIGTERM, signal.SIGINT)
        return {sig: signal.signal(sig, self.stop) for sig in sigs}

    def run_once(self) -> bool:
        """Claim and process at most one op. Returns False when nothing was ready."""
        with self.session_factory() as session:
            op = queue.claim(session, self.worker_id, list(self.handlers), self.lease_s)
            session.commit()
            if op is None:
                return False
            job = _job_from(op)
        self._process(job)
        return True

    def _process(self, job: Job) -> None:
        done = threading.Event()
        beat = threading.Thread(
            target=self._heartbeat_loop, args=(job, done), daemon=True
        )
        beat.start()
        try:
            self._execute(job)
        finally:
            done.set()
            beat.join()

    def _execute(self, job: Job) -> None:
        with self.session_factory() as session:
            try:
                result = self.handlers[job.kind](session, job)
                queue.complete(session, job.id, job.fencing_token, result)
                session.commit()
                return
            except queue.StaleLease:
                session.rollback()
                log.warning("op %s: lease lost, discarding result", job.id)
                return
            except Exception as e:
                session.rollback()
                log.exception("op %s failed on attempt %d", job.id, job.attempt)
                error = f"{type(e).__name__}: {e}"
        self._record_failure(job, error)

    def _record_failure(self, job: Job, error: str) -> None:
        with self.session_factory() as session:
            try:
                queue.fail(session, job.id, job.fencing_token, error)
                session.commit()
            except queue.StaleLease:
                session.rollback()
                log.warning("op %s: lease lost before recording failure", job.id)

    def _heartbeat_loop(self, job: Job, done: threading.Event) -> None:
        while not done.wait(self.lease_s / 3):
            with self.session_factory() as session:
                try:
                    queue.heartbeat(session, job.id, job.fencing_token, self.lease_s)
                    session.commit()
                except queue.StaleLease:
                    log.warning("op %s: heartbeat rejected, lease lost", job.id)
                    job.lease_lost.set()
                    return


def _job_from(op: Operation) -> Job:
    return Job(
        id=op.id,
        org_id=op.org_id,
        kind=op.kind,
        payload=dict(op.payload),
        attempt=op.attempts,
        fencing_token=op.fencing_token,
    )
