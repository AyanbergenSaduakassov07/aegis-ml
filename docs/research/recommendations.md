# Recommendations for the implementation agent

The decisions are confirmed with two amendments: (a) use **mlflow-skinny** in the Aegis processes; (b) put **BentoML behind an adapter**, because the project is in maintenance mode after the Modular acquisition. Phase 2 durability: **build a Postgres ops table with SKIP LOCKED leases and fencing tokens. No Temporal, no DBOS.**

## 1. Fastest vertical slice

`train -> MLflow register -> evaluate -> approved release -> BentoML serve -> call endpoint -> console`

### Process layout (compose on OrbStack, all arm64-native)
| Service | Image / env | Notes |
|---|---|---|
| postgres | `postgres:17` | Two databases: `aegis` (authoritative) and `mlflow` (MLflow backend store). Never join across them. |
| redis | `redis:7` | Rate-limit counters and hints only. No authoritative state. |
| mlflow | `ghcr.io/mlflow/mlflow:v3.18.1` (multi-arch) | `mlflow server --backend-store-uri postgresql://.../mlflow --artifacts-destination file:///mlartifacts --serve-artifacts`. Internal network only. The image lacks `psycopg2`, so extend it with one `pip install psycopg2-binary` layer (UNVERIFIED whether the base image includes it). |
| api | Python 3.12 + uv; `mlflow-skinny==3.18.1` | FastAPI. No bentoml import. |
| worker | Python 3.12 + uv; `mlflow-skinny==3.18.1`, `bentoml==1.4.40`, `scikit-learn` | Executes ops (evaluate, build, serve). The pair resolves on py3.12/aarch64 (verified with `uv pip compile`). |
| model server(s) | worker-spawned `bentoml serve` process (slice) then containerized Bento (later) | One per deployment, on its own port. |

### Calls (verified at the pinned tags)
1. **Train and log** (worker or example script):
   `mlflow.sklearn.log_model(sk_model=m, name="model", signature=infer_signature(X, m.predict(X)), input_example=X[:5], skops_trusted_types=[...only if custom classes])`. Use `name=`, not `artifact_path=`. The default format is **skops**; plain sklearn estimators need no trusted types.
2. **Register:** `mv = mlflow.register_model(model_uri=f"models:/{logged_model.model_id}", name=reg_name, tags={...})` (fluent, `_model_registry/fluent.py:70`). Or use `MlflowClient().create_model_version(name, source, run_id=..., tags=...)`.
3. **Digest (Aegis-owned):** download with `mlflow.artifacts.download_artifacts(artifact_uri=client.get_model_version_download_uri(name, ver))`, then compute a **sha256 Merkle digest over the sorted file list** (path plus bytes). Do the same for the eval dataset file. Do **not** trust `mlflow.data` digests (first 10k rows, md5).
4. **Evaluate (Benchmark Lab v0):** `mlflow.models.evaluate(model=f"models:/{name}/{ver}", data=df, targets="y", model_type="classifier"|"regressor", evaluators=["default"])` returns `EvaluationResult.metrics`. Persist the metrics **into the Aegis eval table** with the dataset sha256. MLflow is the log; Aegis is the record.
5. **Release (Aegis-owned):** create an immutable `release_manifest` row from `{model: name/version/model_id, artifact_digest, dataset_digest, eval_result_ids, serving: {backend: "bentoml", bentoml_version}, policy_version, created_by}`. Store it as **canonical JSON** (sorted keys) with `manifest_digest = sha256(canonical_json)`, shaped as an **in-toto Statement v1** (`_type`, `subject[{name, digest{sha256}}]`, `predicateType: "https://aegis.dev/release/v1"`, `predicate`). Approvals reference `manifest_digest`, so changing any input produces a new digest and invalidates approvals automatically.
6. **Gate:** evaluate policy rules (thresholds, plus regression versus the currently-serving release) and return `passed | failed | inconclusive` (Argo Rollouts semantics: inconclusive means a human decides).
7. **Approve, then project to MLflow:** after approval, `MlflowClient().set_registered_model_alias(name, "aegis-prod", version)` (`client.py:5602`). This is a projection for MLflow UI users; Aegis never reads the alias back as truth.
8. **Serve (worker op):**
   - `bm = bentoml.mlflow.import_model(f"{name}-{ver}", model_uri=f"models:/{name}/{ver}", labels={"aegis_release": manifest_digest[:12]})` (`_bentoml_impl/frameworks/mlflow.py:80`)
   - A generic service file in the repo (one service, `BentoModel` by tag from an env var) that calls `bentoml.mlflow.load_model(tag).predict(df)`.
   - Slice: `srv = bentoml.server.HTTPServer(bento=service_path, port=P, production=True); srv.start()`, then poll `GET /readyz` (or `/health`). Later: `bentoml.bentos.build(...)` + `bentoml.container.build(...)`, and record the **image digest** in the deployment row.
9. **Call:** the Aegis Gateway exposes `POST /v1/projects/{p}/deployments/{d}/infer` using the **Open Inference Protocol v2** body shape (KServe `protocol/rest/v2_endpoints.py`), translates it to the BentoML API, adds auth, rate limiting and token accounting, and writes a Flight Recorder event.
10. **Console:** generate the TS client with `@hey-api/openapi-ts` (template pattern). Pages: Models, Releases (manifest, gates, approvals), Deployments (desired versus observed), Events.

### Do not do in the slice
- No k8s, KServe, Argo or Temporal. No MLflow webhooks yet; poll instead. Webhooks later as hints only, verified with HMAC `v1,` (`mlflow/webhooks/delivery.py`).
- No `transition_model_version_stage`: it has been deprecated since 2.9.
- Do not import `mlflow.gateway` or LiteLLM in the API.

## 2. Build ourselves (the original engineering)
- **Release Engine:** the manifest (in-toto shape, canonical-JSON digest), the approval-to-digest binding and invalidation, the gate evaluator (threshold, regression versus baseline, tri-state), rollback = re-pointing the desired state at the previous approved manifest.
- **Reconciler:** desired versus observed per deployment, the ops table (below), idempotent effects keyed by `(deployment_id, manifest_digest, generation)`.
- **Gateway:** API keys per project, Redis token-bucket per project (Lua or `INCR`+`EXPIRE`), a per-upstream circuit breaker (closed/open/half-open in process memory, state exported to metrics), token accounting written via the Flight Recorder. LLM providers go through thin httpx adapters for OpenAI-compatible and Anthropic APIs.
- **Flight Recorder:** an append-only `events` table (`id bigserial, ts, project_id, actor, kind, subject, payload jsonb, prev_hash, hash`), giving a hash chain for tamper evidence and incident replay ordered by `id`.
- **Serving abstraction:** `ServingBackend` protocol (`prepare(manifest) -> artifact_ref`, `start(artifact_ref, port) -> handle`, `health(handle)`, `stop(handle)`), with `BentoMLBackend` first and `MLflowPyfuncBackend` (`mlflow models serve`) as the fallback.

## 3. Phase 2 durable operations: recommendation

**Choose: a Postgres `ops` table with `FOR UPDATE SKIP LOCKED` leases, heartbeats and fencing tokens, modelled on dstack's `pipeline_tasks/base.py`.** Temporal and DBOS both lose on this project's constraints:

| | Own ops table | DBOS 3.7 | Temporal 1.32 |
|---|---|---|---|
| Postgres authoritative | yes, same DB and same transaction as domain rows | yes, but a separate system schema with its own semantics | **no** (separate history store) |
| Extra services on 16 GB | 0 | 0 | 1 cluster (plus its DB schema) |
| Effect and state in one transaction | **yes** | partial (step outputs checkpointed separately) | no |
| Shows original engineering (portfolio) | **high** | low | low |
| License risk | none | open-core (sharding, suspend, archive are proprietary) | none |
| Long human-in-loop waits | rows in `awaiting_approval` state (natural) | `recv`/events | signals |

### Schema (sketch)
```sql
create table ops (
  id uuid primary key,
  kind text not null,                 -- 'evaluate' | 'build' | 'deploy' | 'rollback' ...
  subject_id uuid not null,           -- e.g. deployment_id
  idempotency_key text not null unique, -- kind:subject:manifest_digest:generation
  status text not null,               -- pending|running|succeeded|failed|dead
  attempt int not null default 0,
  max_attempts int not null default 5,
  run_after timestamptz not null default now(),
  lock_token uuid, lock_expires_at timestamptz, locked_by text,
  last_processed_at timestamptz not null default now(),
  input jsonb not null, output jsonb, error jsonb,
  created_at timestamptz not null default now()
);
create index ops_ready on ops (run_after, last_processed_at) where status in ('pending','running');
```

### Loop
1. **Claim (one transaction):** `UPDATE ops SET lock_token=:t, lock_expires_at=now()+:lease, locked_by=:w, status='running', attempt=attempt+1 WHERE id IN (SELECT id FROM ops WHERE status IN ('pending','running') AND run_after<=now() AND (lock_expires_at IS NULL OR lock_expires_at<now()) ORDER BY last_processed_at LIMIT :n FOR UPDATE SKIP LOCKED) RETURNING *`. An expired lease is reclaimable, which gives at-least-once delivery.
2. **Heartbeat** every lease/3: `UPDATE ... SET lock_expires_at=now()+:lease WHERE id=:id AND lock_token=:t`. If 0 rows are updated, the lease was lost: abort the effect.
3. **Effects are idempotent:** for example, BentoML import tags derive from `name-version`; serve checks the existing handle by deployment and generation; container builds are keyed by manifest digest.
4. **Complete with fencing:** `UPDATE ops SET status='succeeded', output=..., lock_token=NULL WHERE id=:id AND lock_token=:t` **in the same transaction** as the domain update (`deployments.observed_*`) and the Flight Recorder event. If 0 rows are updated, a newer holder exists: roll back.
5. **Retry:** on failure set `status='pending', run_after=now()+backoff(attempt)` with jitter. Set `dead` after `max_attempts` and emit an event.
6. **Reconciler tick:** a periodic op diffs `deployments.desired_manifest_digest` against `observed_manifest_digest` and enqueues `deploy` with `ON CONFLICT (idempotency_key) DO NOTHING`. Use `pg_notify('ops', kind)` after insert to wake workers early; polling every 1-2 s stays as the floor.
7. Use DB `now()` for every lease comparison, never worker clocks.

Tests worth writing first: two workers racing one op (only one claims), a lease expiring mid-effect (the stale worker's completion writes 0 rows), a duplicate enqueue (one row), and a crash after the effect but before completion (the re-run is a no-op).

## 4. Risks
| Risk | Mitigation |
|---|---|
| BentoML stagnates under Modular (14 commits Jul-Dec 2026) | Use the `ServingBackend` adapter and keep `MLflowPyfuncBackend` working in CI from day one. |
| MLflow churn (about one minor per month) and a huge surface | Pin `mlflow-skinny==3.18.1`; use only the client registry, evaluate and artifacts APIs; contract-test them in CI against the pinned server image. |
| skops load failure for custom sklearn classes | Pass `skops_trusted_types` at log time; add a test that loads via `mlflow.pyfunc.load_model` in a clean process. |
| Weak MLflow digests | Use Aegis sha256 Merkle digests; reject a release if the recomputed digest differs at deploy time. |
| Supply chain (LiteLLM 2x in 2026) | `uv lock` with hashes, `uv sync --frozen`, image refs pinned by `@sha256`, no LiteLLM in secret-holding processes. |
| Two Python envs (api versus worker) drifting | One uv workspace with two dependency groups, so both share the lockfile. |
| MLflow alias edited by hand in the MLflow UI | The Reconciler treats the alias as a projection: it detects drift, re-asserts the alias and records an event. |
| RAM on 16 GB | Full stack (pg, redis, mlflow, api, worker, one Bento) is about 3-4 GB (UNVERIFIED estimate). Never add a Temporal or k8s control plane. |

## 5. Reuse map (paths to read before writing the equivalent)
- Leases and fencing: dstack `src/dstack/_internal/server/background/pipeline_tasks/base.py` (Heartbeater L151-215), `volumes.py:162-266` (MPL: read, do not copy).
- Gates: argo-rollouts `pkg/apis/rollouts/v1alpha1/analysis_types.go`, `analysis/analysis.go`.
- Inference contract: kserve `python/kserve/kserve/protocol/rest/v2_endpoints.py`.
- Webhook signing (if Aegis emits webhooks): mlflow `mlflow/webhooks/delivery.py:121` (`v1,` HMAC over id.timestamp.payload).
- Gateway budget ideas: mlflow `mlflow/gateway/budget.py`, `mlflow/gateway/budget_tracker/`.
- Auth and app skeleton: template `backend/app/core/security.py`, `backend/app/api/deps.py`, `backend/app/backend_pre_start.py`, `frontend/openapi-ts.config.ts`.
