"""Worker loop end-to-end and reconciler enqueue, on real Postgres."""

import os
import signal
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from aegis.db import get_engine
from aegis.models import (
    Deployment,
    Evaluation,
    ModelVersion,
    Organization,
    Project,
    Release,
    User,
)
from aegis.ops import enqueue
from aegis.ops.models import Operation
from aegis.ops.reconciler import RECONCILE_KIND, enqueue_drifted
from aegis.ops.worker import Worker, noop_handler

DIGEST = "sha256:" + "0" * 64


@pytest.fixture
def sessions() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@pytest.fixture
def org_id(sessions) -> uuid.UUID:
    with sessions() as s:
        org = Organization(slug="ops-worker", name="Ops")
        s.add(org)
        s.commit()
        return org.id


def _enqueue(sessions, org_id, key: str, payload: dict) -> Operation:
    with sessions() as s:
        op = enqueue(
            s, org_id=org_id, kind="noop", idempotency_key=key, payload=payload
        )
        s.commit()
        return op


def _status(sessions, op_id) -> Operation:
    with sessions() as s:
        return s.get_one(Operation, op_id)


def test_worker_runs_op_end_to_end_and_stops_on_sigterm(sessions, org_id):
    op = _enqueue(sessions, org_id, "e2e", {"sleep_s": 0.2})
    worker = Worker(sessions, {"noop": noop_handler}, lease_s=0.3, poll_s=0.05)

    def stop_when_done() -> None:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if _status(sessions, op.id).status == "succeeded":
                break
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGTERM)

    previous = signal.getsignal(signal.SIGTERM)
    threading.Thread(target=stop_when_done, daemon=True).start()
    worker.run()  # main thread, so the SIGTERM handler is installed for real

    done = _status(sessions, op.id)
    assert done.status == "succeeded"
    assert done.result == {"ok": True, "fencing_token": 1}
    assert worker.stop_event.is_set()
    assert signal.getsignal(signal.SIGTERM) is previous  # handler restored


def test_worker_records_handler_failure_for_retry(sessions, org_id):
    op = _enqueue(sessions, org_id, "fails", {"fail": "kaboom"})
    worker = Worker(sessions, {"noop": noop_handler}, poll_s=0.05)

    assert worker.run_once() is True
    failed = _status(sessions, op.id)
    assert failed.status == "queued"
    assert failed.attempts == 1
    assert "kaboom" in failed.last_error
    assert worker.run_once() is False  # backoff keeps it out of reach


def _deployment(s: Session, org_id: uuid.UUID, **kw) -> Deployment:
    """Minimal valid release chain; rows inserted directly (no MLflow, no BentoML)."""
    user = User(
        org_id=org_id,
        email=f"{uuid.uuid4().hex}@t",
        role="admin",
        api_key_hash=uuid.uuid4().hex,
    )
    project = Project(org_id=org_id, slug=uuid.uuid4().hex[:8], name="p")
    s.add_all([user, project])
    s.flush()
    scope = {"org_id": org_id, "project_id": project.id}
    mv = ModelVersion(
        **scope,
        mlflow_model_name=uuid.uuid4().hex,
        mlflow_version="1",
        mlflow_run_id="r",
        model_uri="m",
        artifact_digest=DIGEST,
        dataset_digest=DIGEST,
        training_config={},
        created_by=user.id,
    )
    s.add(mv)
    s.flush()
    ev = Evaluation(
        **scope,
        model_version_id=mv.id,
        dataset_digest=DIGEST,
        metrics={},
        gates={},
        passed=True,
        policy_version="p",
    )
    s.add(ev)
    s.flush()
    rel = Release(
        **scope,
        model_version_id=mv.id,
        evaluation_id=ev.id,
        manifest={},
        manifest_digest="sha256:" + uuid.uuid4().hex * 2,
        created_by=user.id,
    )
    s.add(rel)
    s.flush()
    dep = Deployment(
        **scope,
        environment="staging",
        provider="local",
        desired_release_id=rel.id,
        **kw,
    )
    s.add(dep)
    s.flush()
    return dep


def test_reconciler_enqueues_drifted_deployments_idempotently(sessions, org_id):
    with sessions() as s:
        drifted = _deployment(s, org_id, status="pending", revision=3)
        in_sync = _deployment(s, org_id, status="ready", revision=1)
        stuck = _deployment(s, org_id, status="pending", revision=2)
        fresh = _deployment(s, org_id, status="pending", revision=1)
        for d in (in_sync, stuck, fresh):
            d.observed_release_id = d.desired_release_id
        stuck.updated_at = datetime.now(UTC) - timedelta(hours=1)
        s.commit()

    expected = {
        f"deployment:{drifted.id}:rev:3",
        f"deployment:{stuck.id}:rev:2",
    }
    for _ in range(2):
        with sessions() as s:
            ops = enqueue_drifted(s, pending_after_s=60)
            s.commit()
        assert {o.idempotency_key for o in ops} == expected

    with sessions() as s:
        rows = s.scalars(
            select(Operation).where(Operation.kind == RECONCILE_KIND)
        ).all()
    assert len(rows) == 2
    assert {r.payload["deployment_id"] for r in rows} == {
        str(drifted.id),
        str(stuck.id),
    }
    assert all(r.org_id == org_id for r in rows)
