# Durable operations

Code: `backend/src/aegis/ops/`. Migration: `backend/migrations/versions/0002_operations.py`. Decision: ADR 0001 (Postgres ops table, no Temporal/Celery; Redis not required).

## Guarantee
**At-least-once.** An op can run more than once: a worker may crash after its effect and before `complete()`, or lose its lease mid-effect. Handlers must make external effects idempotent and use the fencing token to reject stale writers. Nothing here is exactly-once.

## Table `operations`
`id, org_id → organizations, kind, payload jsonb, idempotency_key, status, attempts, max_attempts, lease_owner, lease_expires_at, fencing_token bigint, run_after, last_error, result jsonb, created_at, updated_at`.
Unique `(org_id, kind, idempotency_key)`. Status: `queued | running | succeeded | failed | dead`. Partial index on `run_after` where status is `queued` or `running`.

## API (`aegis.ops`, none of them commit; the caller owns the transaction)
| Call | Behaviour |
|---|---|
| `enqueue(session, org_id=, kind=, idempotency_key=, payload=, max_attempts=)` | `INSERT ... ON CONFLICT DO NOTHING`, then returns the row, new or existing |
| `claim(session, worker_id, kinds, lease_s)` | One `UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1)` over `queued` rows, or `running` rows whose lease expired, with `run_after <= now()`. Sets `running`, `attempts+1`, `fencing_token+1`, lease. First moves expired leases with no attempts left to `dead` |
| `heartbeat(session, op_id, token, lease_s)` | Extends the lease |
| `complete(session, op_id, token, result)` | `succeeded`; commit it in the same transaction as the domain update |
| `fail(session, op_id, token, error)` | Back to `queued` with `run_after = now() + uniform(0, min(300, 2·2^(attempt-1)))` s (full jitter); `dead` once `attempts >= max_attempts` |

`heartbeat`, `complete` and `fail` update only `WHERE id = :id AND fencing_token = :token AND status = 'running'`. Zero rows means `StaleLease` (a 409 `Conflict`). Every lease comparison uses the DB's `now()`, never the worker's clock.

## Worker (`aegis.ops.worker.Worker`)
`Worker(sessionmaker, {kind: handler}, lease_s=30, poll_s=1).run()` claims, runs `handler(session, job)`, then calls `complete()` and commits in one transaction. A handler exception rolls back and calls `fail()`. A background thread heartbeats every `lease_s/3`. If the heartbeat is rejected, it sets `job.lease_lost` so long handlers can stop early. On SIGTERM or SIGINT the worker finishes the op in flight and exits. Only `noop_handler` ships; the integrator registers the train and deploy handlers.

## Reconciler (`aegis.ops.reconciler.enqueue_drifted`)
Finds deployments where `observed_release_id IS DISTINCT FROM desired_release_id`, or where status is `pending` and `updated_at` is older than `pending_after_s`. Enqueues `deployment.reconcile` with key `deployment:{id}:rev:{revision}`. It only enqueues; it calls no provider. Run it on a timer, or as a periodic op.

## Integration notes
- `migrations/env.py` imports only `aegis.models`. Add `import aegis.ops.models`, or alembic autogenerate will propose dropping `operations`.
- Tests that use `Base.metadata` for TRUNCATE see `operations` only after `aegis.ops` is imported. The `test_ops*` modules import it at collection time.
- Not yet done: `pg_notify` wake-ups (polling is the floor), metrics, and an admin view of `dead` ops.
