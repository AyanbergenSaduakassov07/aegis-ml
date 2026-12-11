# Phase 2 — durable execution and failure recovery

Exit: train/evaluate/deploy run as worker operations; a worker killed mid-deploy converges after restart; duplicate requests are no-ops; a Redis outage degrades only rate limiting.

### P2.1 Train and evaluate as operations
- **Owner / branch:** C · `agent/ops-train-eval` · **Needs:** — · **Model:** Sonnet

```
Follow the standard preamble and finish. Read docs/architecture/durable-ops.md,
backend/src/aegis/ops/{queue,worker}.py, backend/src/aegis/services/lifecycle.py.
1. POST /projects/{id}/model-versions and POST /model-versions/{id}/evaluations return
   202 + {operation_id} and enqueue `model.train` / `model.evaluate` with an
   Idempotency-Key header (required; 422 if missing) as the idempotency key.
2. Register handlers that call the existing lifecycle services inside the handler's
   transaction; `complete()` commits with the domain rows. Store result ids in
   `operations.result`.
3. GET /operations/{id} (tenant-scoped, 404 cross-org) returns status, attempts,
   last_error, result.
4. `aegis worker` CLI entrypoint runs the Worker with all handlers.
5. Keep a synchronous path only for tests that need it; the API never trains inline.
Acceptance: same Idempotency-Key twice → one operation, one model version; handler
failure → retried with backoff, then dead with last_error; cross-org GET → 404;
lifecycle tests rewritten to enqueue + run worker to completion.
Update the console (or leave a PROJECT_STATUS note for E) to poll operations.
```

### P2.2 Deploy as a fenced operation + reconcile loop
- **Owner / branch:** C · `agent/ops-deploy` · **Needs:** P2.1 · **Model:** Opus

```
Follow the standard preamble and finish. Read backend/src/aegis/services/deployments.py
(_record_desired, deploy_release, _record_observed), backend/src/aegis/ops/reconciler.py,
backend/tests/test_deploy_fencing.py.
1. POST deploy records desired state (tx1, unchanged) and enqueues `deployment.apply`
   keyed `deployment:{id}:rev:{revision}`; returns 202 + operation id.
2. Handler: verify (approval, policy, digests) → provider.apply → _record_observed fenced on
   BOTH deployment revision and the operation fencing token. Before any external effect
   check `job.lease_lost`; provider calls must be idempotent per
   (deployment_id, revision) — reuse a running server for the same revision.
3. `deployment.reconcile` handler: if observed != desired, re-run apply for the current
   revision; if a superseded server exists, delete it. Never acts on a stale revision.
4. Reconciler loop in the worker: every N seconds (config) call enqueue_drifted under a
   Postgres advisory lock so only one worker schedules.
5. Remove the in-request apply path.
Acceptance: existing fencing tests ported to the operation path; lease lost before apply
→ no provider call; reconcile converges a deployment whose server was killed externally;
two workers + reconcile timer → one apply per revision.
```

### P2.3 Crash-recovery and duplicate-request tests
- **Owner / branch:** C · `agent/ops-chaos` · **Needs:** P2.2 · **Model:** Sonnet

```
Follow the standard preamble and finish. Read backend/tests/test_ops_worker.py and the
deploy handler from P2.2.
Write tests marked `chaos` that run REAL worker subprocesses (`aegis worker`):
1. SIGKILL the worker after provider.apply started but before _record_observed (use a
   test-only env hook that sleeps at that point). Restart a worker; assert the lease
   expires, the op is reclaimed with a higher fencing token, the deployment converges to
   ready, exactly one serving process exists for the revision.
2. SIGKILL during train: model version created at most once (idempotent MLflow run tagging
   by operation id; reuse the run on retry).
3. 20 concurrent identical deploy requests → one revision, one operation, one server.
4. Postgres restart during a worker loop (docker compose restart postgres) → worker
   reconnects and continues; no op stuck in running past its lease.
Document results in docs/architecture/durable-ops.md "Failure scenarios" with the real
test names. Acceptance scenarios proven: worker crash during deployment, duplicate
deployment requests.
```

### P2.4 Deterministic provider identifiers
- **Owner / branch:** integrator · `agent/provider-ids` · **Needs:** P2.2 · **Model:** Sonnet

```
Follow the standard preamble and finish. Read backend/src/aegis/providers/local_bento.py
(the pid-reuse `shortcut:`) and providers/base.py.
1. Name every serving instance deterministically: `aegis-{deployment_id[:8]}-r{revision}`.
2. LocalBentoProvider: track processes by a pidfile + process start time + cmdline match
   (psutil), never a bare pid; `observe(ref)` reports running/absent.
3. Add `list_instances()` to the provider contract so reconcile can find and delete
   orphans (instances whose deployment revision is superseded or unknown).
Acceptance: a reused pid with a different cmdline is never killed; orphan detection test;
contract doc updated in docs/architecture/vertical-slice.md.
```

### P2.5 Redis: rate limits, wake-ups, outage behaviour
- **Owner / branch:** integrator · `agent/redis` · **Needs:** — · **Model:** Sonnet

```
Follow the standard preamble and finish. Read backend/src/aegis/services/gateway.py and
compose.yml.
1. Add redis:7 to compose (arm64), `AEGIS_REDIS_URL` setting, redis-py client.
2. Gateway: per-project token bucket in one Lua script (atomic), limits from a
   `project_limits` table (Postgres is the source; Redis holds counters only). 429 with
   Retry-After.
3. Worker wake-up: enqueue publishes a hint (Redis pub/sub or Postgres LISTEN/NOTIFY —
   choose and record in ADR 0003); polling remains the fallback.
4. Outage policy: Redis down → gateway fails OPEN for authenticated callers with a
   configurable per-process in-memory limiter, logs and counts the degradation; deploy
   and audit never depend on Redis.
Acceptance (real Redis): limit enforced across two API processes; `docker compose stop
redis` mid-traffic → requests still served under the local limiter, deployments still
converge, then recover when Redis returns. Acceptance scenario proven: Redis interruption.
```

### P2.6 Compose profiles and MLflow server
- **Owner / branch:** B · `agent/compose-profiles` · **Needs:** — · **Model:** Sonnet

```
Follow the standard preamble and finish. Read compose.yml, backend/src/aegis/config.py
(mlflow_tracking_uri), docs/research/recommendations.md §1 process layout.
1. `AEGIS_MLFLOW_TRACKING_URI` setting (default keeps local sqlite for native dev).
2. Compose profiles: `core` (postgres, redis), `mvp` (+ mlflow server on its own Postgres
   DB with proxied artifacts, api, worker), `obs` (reserved for Phase 4). Dockerfiles for
   api and worker (uv, non-root, arm64 + amd64).
3. Document memory per profile with REAL `docker stats` numbers in
   docs/runbooks/local-profiles.md (measured, not estimated).
Acceptance: `docker compose --profile mvp up --wait` then the e2e lifecycle test passes
against the containers; mlflow not reachable from the host except via its port when
explicitly enabled.
```

### P2.7 Operations API and console view
- **Owner / branch:** E · `agent/console-ops` · **Needs:** P2.1, P1.1 · **Model:** Sonnet

```
Follow the standard preamble and finish. Read frontend/src/pages/ProjectPage.tsx and the
operations endpoints from P2.1.
1. Backend: GET /projects/{id}/operations (filter by status/kind, paginated) and
   POST /operations/{id}/retry for dead ops (admin, audited, new attempt budget).
2. Console: Operations page — table (kind, status, attempts, lease expiry, last_error),
   live refresh while any op is queued/running, retry button for dead ops; deployments
   show their in-flight operation.
Acceptance: Playwright — train shows queued → running → succeeded; a forced failure shows
dead + retry succeeds.
```

### P2.8 Phase 2 review gate
- **Owner / branch:** F · `agent/review-phase-2` · **Needs:** P2.1–P2.7 · **Model:** Opus
- Run the review gate prompt with N = 2. Focus: fencing on every external effect, lease expiry under slow providers, advisory-lock reconciler, Redis fail-open abuse.
