"""Reconciler tick: enqueue `deployment.reconcile` for drifted or stuck deployments.

Pure enqueue, no provider calls. The idempotency key pins one op per deployment revision,
so repeated ticks are no-ops until the revision changes. Delivery is at-least-once; the
`deployment.reconcile` handler (wired by the integrator) must be idempotent.
"""

import logging
from datetime import timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from aegis.models import Deployment
from aegis.ops.models import Operation
from aegis.ops.queue import enqueue

log = logging.getLogger(__name__)

RECONCILE_KIND = "deployment.reconcile"


def enqueue_drifted(session: Session, pending_after_s: float = 60.0) -> list[Operation]:
    """Enqueue one op per deployment whose desired != observed release, or that has been
    `pending` for longer than `pending_after_s`. Does not commit."""
    stale_cutoff = func.now() - timedelta(seconds=pending_after_s)
    drifted = session.scalars(
        select(Deployment).where(
            or_(
                Deployment.observed_release_id.is_distinct_from(
                    Deployment.desired_release_id
                ),
                and_(
                    Deployment.status == "pending", Deployment.updated_at < stale_cutoff
                ),
            )
        )
    ).all()
    ops = [
        enqueue(
            session,
            org_id=d.org_id,
            kind=RECONCILE_KIND,
            idempotency_key=f"deployment:{d.id}:rev:{d.revision}",
            payload={
                "deployment_id": str(d.id),
                "revision": d.revision,
                "desired_release_id": str(d.desired_release_id),
            },
        )
        for d in drifted
    ]
    log.info("reconciler: %d drifted deployments", len(ops))
    return ops
