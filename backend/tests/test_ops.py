"""Durable ops queue on real Postgres: idempotency, SKIP LOCKED claims, fencing, retries."""

import threading
import time
import uuid

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from aegis.db import get_engine
from aegis.models import Organization
from aegis.ops import StaleLease, claim, complete, enqueue, fail, heartbeat
from aegis.ops.models import Operation
from aegis.ops.queue import backoff_s

KIND = "noop"


@pytest.fixture
def sessions() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


@pytest.fixture
def org_id(sessions) -> uuid.UUID:
    with sessions() as s:
        org = Organization(slug=f"ops-{uuid.uuid4().hex[:8]}", name="Ops")
        s.add(org)
        s.commit()
        return org.id


def _enqueue(sessions, org_id, key: str, **kw) -> Operation:
    with sessions() as s:
        op = enqueue(s, org_id=org_id, kind=KIND, idempotency_key=key, **kw)
        s.commit()
        return op


def _claim(sessions, worker: str, lease_s: float = 30.0) -> Operation | None:
    with sessions() as s:
        op = claim(s, worker, [KIND], lease_s)
        s.commit()
        return op


def _get(sessions, op_id) -> Operation:
    with sessions() as s:
        return s.get_one(Operation, op_id)


def test_enqueue_is_idempotent_per_org_kind_key(sessions, org_id):
    first = _enqueue(sessions, org_id, "k1", payload={"a": 1})
    again = _enqueue(sessions, org_id, "k1", payload={"a": 2})
    other = _enqueue(sessions, org_id, "k2")

    assert again.id == first.id
    assert again.payload == {"a": 1}
    assert other.id != first.id
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Operation)) == 2


def test_concurrent_claimers_skip_a_locked_op(sessions, org_id):
    """Claimers hold their transaction open until all have tried: only one gets the op."""
    _enqueue(sessions, org_id, "only")
    n = 4
    barrier = threading.Barrier(n)
    got: list[uuid.UUID | None] = [None] * n

    def worker(i: int) -> None:
        with sessions() as s:
            barrier.wait()
            op = claim(s, f"w{i}", [KIND], 30)
            got[i] = op.id if op else None
            barrier.wait()  # nobody commits before every claimer has run its claim
            s.commit()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sum(g is not None for g in got) == 1


def test_concurrent_claimers_drain_queue_without_duplicates(sessions, org_id):
    total = 30
    for i in range(total):
        _enqueue(sessions, org_id, f"k{i}")
    claimed: list[list[uuid.UUID]] = [[] for _ in range(4)]

    def drain(i: int) -> None:
        while (op := _claim(sessions, f"w{i}")) is not None:
            claimed[i].append(op.id)

    threads = [threading.Thread(target=drain, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    ids = [op_id for batch in claimed for op_id in batch]
    assert len(ids) == total
    assert len(set(ids)) == total


def test_expired_lease_is_reclaimed_and_old_holder_is_fenced(sessions, org_id):
    op = _enqueue(sessions, org_id, "lease")
    old = _claim(sessions, "old", lease_s=0.05)
    assert old.fencing_token == 1
    assert _claim(sessions, "other") is None  # lease still live

    time.sleep(0.2)
    new = _claim(sessions, "new")

    assert new.id == op.id
    assert new.fencing_token == 2
    assert new.lease_owner == "new"
    with sessions() as s, pytest.raises(StaleLease):
        complete(s, op.id, old.fencing_token, {"from": "old"})
    with sessions() as s, pytest.raises(StaleLease):
        heartbeat(s, op.id, old.fencing_token, 30)
    with sessions() as s:
        heartbeat(s, op.id, new.fencing_token, 30)
        complete(s, op.id, new.fencing_token, {"from": "new"})
        s.commit()
    done = _get(sessions, op.id)
    assert (done.status, done.result, done.lease_owner) == (
        "succeeded",
        {"from": "new"},
        None,
    )


def test_fail_backs_off_then_goes_dead(sessions, org_id):
    op = _enqueue(sessions, org_id, "retry", max_attempts=2)
    first = _claim(sessions, "w")
    with sessions() as s:
        failed = fail(s, op.id, first.fencing_token, "boom", base_delay_s=60)
        s.commit()
    assert failed.status == "queued"
    assert failed.last_error == "boom"
    assert failed.lease_owner is None
    assert _claim(sessions, "w") is None  # run_after is in the future

    with sessions() as s:
        s.execute(update(Operation).values(run_after=func.now()))
        s.commit()
    second = _claim(sessions, "w")
    assert (second.attempts, second.fencing_token) == (2, 2)
    with sessions() as s:
        dead = fail(s, op.id, second.fencing_token, "boom again")
        s.commit()
    assert dead.status == "dead"
    with sessions() as s, pytest.raises(StaleLease):
        fail(s, op.id, first.fencing_token, "late")


def test_expired_lease_with_no_attempts_left_goes_dead(sessions, org_id):
    op = _enqueue(sessions, org_id, "crash", max_attempts=1)
    _claim(sessions, "crashed", lease_s=0.05)
    time.sleep(0.2)

    assert _claim(sessions, "w") is None
    assert _get(sessions, op.id).status == "dead"


def test_backoff_is_exponential_capped_and_jittered():
    for attempt, cap in [(1, 2.0), (3, 8.0), (20, 300.0)]:
        samples = [backoff_s(attempt, 2.0, 300.0) for _ in range(200)]
        assert all(0 <= x <= cap for x in samples)
        assert len(set(samples)) > 1
