"""Durable operations on Postgres: idempotent enqueue, leased claims with fencing tokens.

Delivery is AT-LEAST-ONCE, never exactly-once. A worker can crash after its effect but
before `complete()`, or lose its lease mid-effect; the op then runs again under a higher
fencing token. Handlers must make external effects idempotent and should pass the fencing
token to anything that can reject a stale writer.

None of these functions commit. The caller owns the transaction, so `complete()` can share
one transaction with the domain update it reports.
"""

import logging
import random
import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from aegis.errors import Conflict
from aegis.ops.models import Operation

log = logging.getLogger(__name__)

DEFAULT_BASE_DELAY_S = 2.0
DEFAULT_MAX_DELAY_S = 300.0


class StaleLease(Conflict):
    """The caller's fencing token no longer matches: another worker owns (or finished) the op."""


def enqueue(
    session: Session,
    *,
    org_id: uuid.UUID,
    kind: str,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
    max_attempts: int = 5,
) -> Operation:
    """Insert an op, or return the existing one for (org_id, kind, idempotency_key)."""
    stmt = (
        insert(Operation)
        .values(
            id=uuid.uuid4(),
            org_id=org_id,
            kind=kind,
            idempotency_key=idempotency_key,
            payload=payload or {},
            max_attempts=max_attempts,
        )
        .on_conflict_do_nothing(constraint="uq_operations_idem")
    )
    session.execute(stmt)
    return session.scalars(
        select(Operation).where(
            Operation.org_id == org_id,
            Operation.kind == kind,
            Operation.idempotency_key == idempotency_key,
        )
    ).one()


def _bury_exhausted(session: Session) -> None:
    """Expired leases whose attempts are used up go to `dead` instead of being reclaimed."""
    exhausted = (
        select(Operation.id)
        .where(
            Operation.status == "running",
            Operation.lease_expires_at < func.now(),
            Operation.attempts >= Operation.max_attempts,
        )
        .with_for_update(skip_locked=True)
    )
    session.execute(
        update(Operation)
        .where(Operation.id.in_(exhausted))
        .values(
            status="dead",
            lease_owner=None,
            lease_expires_at=None,
            last_error="lease expired after max_attempts",
        )
    )


def claim(
    session: Session, worker_id: str, kinds: Sequence[str], lease_s: float
) -> Operation | None:
    """Lease one ready op (queued, or running with an expired lease); bump its fencing token."""
    _bury_exhausted(session)
    ready = (
        select(Operation.id)
        .where(
            Operation.kind.in_(kinds),
            Operation.run_after <= func.now(),
            or_(
                Operation.status == "queued",
                and_(
                    Operation.status == "running",
                    Operation.lease_expires_at < func.now(),
                ),
            ),
        )
        .order_by(Operation.run_after, Operation.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    stmt = (
        update(Operation)
        .where(Operation.id == ready)
        .values(
            status="running",
            attempts=Operation.attempts + 1,
            fencing_token=Operation.fencing_token + 1,
            lease_owner=worker_id,
            lease_expires_at=func.now() + timedelta(seconds=lease_s),
        )
        .returning(Operation)
        .execution_options(populate_existing=True)
    )
    op = session.scalars(stmt).one_or_none()
    if op is not None:
        log.info(
            "claimed op %s kind=%s token=%d attempt=%d",
            op.id,
            op.kind,
            op.fencing_token,
            op.attempts,
        )
    return op


def _fenced_update(
    session: Session, op_id: uuid.UUID, token: int, **values: Any
) -> Operation:
    stmt = (
        update(Operation)
        .where(
            Operation.id == op_id,
            Operation.fencing_token == token,
            Operation.status == "running",
        )
        .values(**values)
        .returning(Operation)
        .execution_options(populate_existing=True)
    )
    op = session.scalars(stmt).one_or_none()
    if op is None:
        raise StaleLease(f"operation {op_id}: fencing token {token} is stale")
    return op


def heartbeat(
    session: Session, op_id: uuid.UUID, token: int, lease_s: float
) -> Operation:
    return _fenced_update(
        session, op_id, token, lease_expires_at=func.now() + timedelta(seconds=lease_s)
    )


def complete(
    session: Session,
    op_id: uuid.UUID,
    token: int,
    result: dict[str, Any] | None = None,
) -> Operation:
    return _fenced_update(
        session,
        op_id,
        token,
        status="succeeded",
        result=result,
        lease_owner=None,
        lease_expires_at=None,
    )


def backoff_s(attempt: int, base_s: float, max_s: float) -> float:
    """Exponential backoff with full jitter: uniform(0, min(max, base * 2**(attempt-1)))."""
    return random.uniform(0, min(max_s, base_s * 2 ** max(attempt - 1, 0)))


def fail(
    session: Session,
    op_id: uuid.UUID,
    token: int,
    error: str,
    *,
    base_delay_s: float = DEFAULT_BASE_DELAY_S,
    max_delay_s: float = DEFAULT_MAX_DELAY_S,
) -> Operation:
    """Requeue with backoff, or mark `dead` once attempts reach max_attempts."""
    current = session.get(Operation, op_id, populate_existing=True)
    if current is None or current.fencing_token != token:
        raise StaleLease(f"operation {op_id}: fencing token {token} is stale")
    released = {"lease_owner": None, "lease_expires_at": None, "last_error": error}
    if current.attempts >= current.max_attempts:
        log.warning("op %s dead after %d attempts: %s", op_id, current.attempts, error)
        return _fenced_update(session, op_id, token, status="dead", **released)
    delay = backoff_s(current.attempts, base_delay_s, max_delay_s)
    return _fenced_update(
        session,
        op_id,
        token,
        status="queued",
        run_after=func.now() + timedelta(seconds=delay),
        **released,
    )
