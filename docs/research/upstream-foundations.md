# Upstream foundations: evidence log

Researched 2026-12-11. Sources: `gh api` (repo metadata, releases, trees, contents, license), shallow clones at pinned tags (MLflow v3.18.1, BentoML v1.4.40, dstack 0.22.11), PyPI JSON, `docker buildx imagetools inspect`, `uv pip compile` (py3.12, aarch64-apple-darwin). Anything not checked against source or a registry is marked UNVERIFIED.

Legend: **arm64** = multi-arch image or arm64/py3-none-any wheel confirmed.

---

## 1. mlflow/mlflow (tracking + registry): DEPENDENCY

- **Pin:** `v3.18.1`, 2026-12-09 (PyPI latest). `v3.12.1` and `v3.8.2` were published later (12-10/12-11) but are backport patches for older lines, so 3.18.1 is the current line. License Apache-2.0. No NOTICE file at the tag; keep LICENSE when vendoring.
- **arm64:** `ghcr.io/mlflow/mlflow:v3.18.1` ships linux/amd64 and linux/arm64 (`.github/workflows/push-images.yml:119` builds `platforms: linux/amd64,linux/arm64`). Wheels are pure Python. `docker/Dockerfile` is just `pip install mlflow==$VERSION` on python:3.11-slim.
- **Packages:** `mlflow` (server, UI, alembic/flask/gunicorn/huey/graphene/docker deps), `mlflow-skinny` (client; `libs/skinny/pyproject.toml`), `mlflow-tracing` (`libs/tracing`). Aegis API/worker should use **mlflow-skinny**. Run the full `mlflow` only in the tracking-server container.
- **Registry APIs verified** in `mlflow/tracking/client.py` (MlflowClient):
  - `create_registered_model` (L4091), `create_model_version` (L4717), `get_model_version` (L5162), `search_model_versions` (L5279), `set_model_version_tag` (L5411)
  - `set_registered_model_alias(name, alias, version)` (L5602), `delete_registered_model_alias` (L5691), `get_model_version_by_alias` (L5788)
  - `get_model_version_download_uri` (L5231); LoggedModel APIs: `get_logged_model` (L5988), `search_logged_models` (L6085)
  - `transition_model_version_stage` (L4995) is **deprecated since 2.9** (L4459). Do not use stages.
  - Fluent `mlflow.register_model(model_uri, name, await_registration_for, *, tags, env_pack)` is at `mlflow/tracking/_model_registry/fluent.py:70`.
- **ModelVersion entity** (`mlflow/entities/model_registry/model_version.py`): `name, version, source, run_id, status, tags, aliases, model_id, deployment_job_state`. It has **no content digest field**.
- **Logging:** `mlflow.sklearn.log_model(sk_model, artifact_path=None, ..., registered_model_name, signature, input_example, ..., name, skops_trusted_types, ...)` (`mlflow/sklearn/__init__.py:394`). In MLflow 3, use `name=`; `artifact_path` is the legacy parameter. The **default serialization is skops** outside Databricks (`_get_default_serialization_format`, L110). Trusted types are stored in the flavor conf (L598) and passed to `skops.io.load(path, trusted=...)` (L566). A custom transformer class must be listed in `skops_trusted_types` at log time, or loading fails.
- **Evaluation:** classical `mlflow.models.evaluate(model, data, *, model_type, targets, predictions, evaluators, extra_metrics, model_id, ...)` (`mlflow/models/evaluation/base.py:1101`). LLM `mlflow.genai.evaluate` (`mlflow/genai/evaluation/base.py:72`).
- **Dataset digest is weak:** `mlflow/data/digest_utils.py` uses `MAX_ROWS = 10000` (L7) and hashes `df.head(MAX_ROWS)` over string and numeric columns only, as an md5 together with `len(df)`. It is **not a content hash**: edits after row 10k or in non-numeric/non-string columns go undetected. **Aegis must compute its own sha256 for dataset and artifact digests.**
- **Webhooks (overlap with Flight Recorder triggers):** `mlflow/webhooks/` and `mlflow/entities/webhook.py`. Events: `registered_model.created`, `model_version.created`, `model_version_tag.set/deleted`, `model_version_alias.created/deleted`, prompt events, and `budget_policy.exceeded` (L100-145). Delivery uses HMAC-SHA256 `v1,<b64>` over `delivery_id.timestamp.payload` with replay timestamp, urllib3 Retry and an SSRF-guarded adapter (`mlflow/webhooks/delivery.py:5-131`). This is useful as a hint channel only. Aegis must still poll/reconcile, because a webhook is not durable state.
- **MLflow AI Gateway (overlaps the Aegis Gateway):** `mlflow/gateway/` holds `budget.py`, `budget_tracker/`, `guardrails.py`, `provider_registry.py`, fallback providers and traffic split. `mlflow/server/gateway_api.py:518` says "Use LiteLLM as fallback for unsupported providers". It ships as extra `mlflow[gateway]` (pyproject L103: fastapi, slowapi, tiktoken, uvicorn). It is a reference only: Aegis owns gateway policy.
- **Auth:** `mlflow/server/auth/` (`mlflow server --app-name basic-auth`) plus workspaces (`MLFLOW_ENABLE_WORKSPACES`). Aegis should keep MLflow on the internal network only and never expose it to tenants.
- **Strengths:** the de-facto registry; aliases fit well as a *projection* of Aegis release state; pure-Python client; multi-arch image; Postgres backend store via `SqlAlchemyStore` (`mlflow/store/model_registry/sqlalchemy_store.py:95`).
- **Weaknesses:** a huge surface (prompts, skills, MCP registry, gateway, jobs) and fast churn (minor release about monthly: 3.14 Jun to 3.18 Nov); aliases are mutable, so there is no history or approval; the digest is weak; the full package is heavy.
- **Aegis builds itself:** immutable release manifests, approvals, gate evaluation, the full-content digest, and alias history (the Flight Recorder records every alias move).

## 2. bentoml/BentoML (packaging/serving): DEPENDENCY, behind an adapter (maintenance risk)

- **Pin:** `v1.4.40`, 2026-10-23. Apache-2.0. Python >=3.9.
- **Ownership:** **acquired by Modular, 2026-02-10** (modular.com/blog/bentoml-joins-modular; forum.modular.com/t/2706). The README links to forum.modular.com. Commits "docs: Remove BentoCloud" (#5741, #5765, Oct 2026). **Activity is falling:** 100+ commits in H1 2025 (API page cap), 45 in H1 2026, 14 from Jul to Dec 2026. Releases: 1.4.38 Apr, 1.4.39 May, 1.4.40 Oct. Treat it as **maintenance-mode risk**. The license stays Apache-2.0.
- **APIs verified:**
  - Service SDK: `@bentoml.service` (`src/_bentoml_sdk/service/factory.py:533-551`), `@bentoml.api` / `@bentoml.task` / `on_startup` / `on_shutdown` (`src/_bentoml_sdk/decorators.py`), `bentoml.models.BentoModel` (`src/_bentoml_sdk/models/base.py:66`).
  - MLflow bridge: `bentoml.mlflow.import_model(name, model_uri, *, signatures, labels, custom_objects, external_modules, metadata)` and `bentoml.mlflow.load_model(tag) -> mlflow.pyfunc.PyFuncModel` (`src/_bentoml_impl/frameworks/mlflow.py:48,80`). Model folder: `mlflow_model`.
  - Build: `bentoml.bentos.build(service, *, name, labels, include, exclude, envs, docker, python, models, version, build_ctx, platform, args)` (`src/bentoml/bentos.py:276`), `build_bentofile` (L382), `containerize(bento_tag, **kw)` (L455), `export_bento` (L166).
  - Run: `bentoml.serve(bento, server_type="http", production=True, host, port, api_workers, ...)` (L481), `bentoml.server.HTTPServer(...).start()/get_client()/stop()` (`src/bentoml/server.py:320-387`). Health: `livez` (default `/health`), `readyz`, and a metrics endpoint (`src/_bentoml_impl/server/app.py:229,412,432`).
- **Deps:** OTel API/SDK `~=1.20`, instrumentation `~=0.41b0` (both resolve to current versions), `cattrs<23.2.0`, `pydantic<3`, `starlette`, `uvicorn`, `nvidia-ml-py`, `kantoku`, `simple-di`. **Co-install check:** `mlflow==3.18.1 + bentoml==1.4.40 + scikit-learn` resolves on py3.12/aarch64-darwin (cattrs 23.1.2, otel 1.46.1/0.67b1, starlette 1.10.0, pydantic 2.14.4, fastapi 0.167.0, numpy 2.5.5, pandas 3.1.2). That is 412 pinned packages with full mlflow, or 291 with mlflow-skinny.
- **arm64:** pure-Python wheel. `bentoml containerize` builds for the host platform via buildx; `platform=` is supported. No first-party `bento-server` base image could be inspected (UNVERIFIED).
- **Strengths:** a simple service model, adaptive batching, a generated OpenAPI and client, and production via a uvicorn/circus-like supervisor.
- **Weaknesses:** maintenance risk; a DI container (`simple-di`) and a local `~/bentoml` store, which is mutable state outside Postgres; Bento versions are random, not content-addressed; a heavy OTel pin set.
- **Alternative already in the stack:** MLflow's own scoring server (FastAPI-based: `mlflow/pyfunc/scoring_server/__init__.py:445`) plus `mlflow models build-docker` (`mlflow/models/python_api.py:20`). This is a zero-new-dependency fallback if BentoML stalls.
- **Aegis builds itself:** the deployment record (bento tag plus image digest), the serving lifecycle via the Reconciler, and canary/traffic routing in the Gateway.

## 3. zenml-io/zenml: ARCHITECTURAL REFERENCE

- **Pin:** `0.99.0`, 2026-11-19. Repo license Apache-2.0. **But** the dashboard repo `zenml-io/zenml-dashboard` has **no license** (GitHub `license: null`, so all rights reserved by default). The server image bundles the dashboard, so do not copy UI code. RBAC exists only as an interface in OSS (`src/zenml/zen_server/rbac/rbac_interface.py`: `check_permissions`, `list_allowed_resource_ids`); a `feature_gate/` package (`src/zenml/zen_server/feature_gate/feature_gate_interface.py`) gates Pro features. There is a CLA (`CLA.md`).
- **Useful references:** Model Control Plane (`src/zenml/model/model.py`; `src/zenml/models/v2/core/model_version.py`, `model_version_artifact.py`, `model_version_pipeline_run.py`) links model versions to artifacts and runs, close to the Aegis manifest binding. Deployers: `src/zenml/deployers/{docker,local,server}/`. Stack/component abstraction: `src/zenml/stack/`.
- **arm64:** the `zenml` wheel is pure Python. The server image tag `zenmldocker/zenml-server:0.99.0` could not be inspected (UNVERIFIED).
- **Weaknesses:** owns orchestration and the stack, so it overlaps Aegis as a whole competing control plane; open-core gating; SQLModel store.
- **Verdict:** reference only. Do not depend on it.

## 4. mlrun/mlrun: REJECTED

- **Pin:** stable `v1.13.0` (PyPI 2026-11-04); `v1.14.0-rc10` pre-release 2026-11-29. Apache-2.0, no NOTICE.
- **Blocking:** PyPI `requires_python <3.12,>=3.11`, which is **incompatible with Python 3.12**. `mlrun/mlrun:1.13.0` is **linux/amd64 only** (Rosetta/QEMU on the M5). It is k8s- and Nuclio-centric (`server/`, `dockerfiles/mlrun-api`, `mlrun-kfp`).
- **Reference value:** low. Its model-monitoring and serving-graph concepts are covered better elsewhere.

## 5. kserve/kserve: ARCHITECTURAL REFERENCE (API contracts); deferred for the k8s Edge/scale phase

- **Pin:** `v0.21.0`, 2026-09-25 (`v0.22.0-rc1` 2026-12-09). Apache-2.0.
- **Files:** `pkg/apis/serving/v1beta1/inference_service.go` (InferenceService CRD), `pkg/apis/serving/v1alpha1/inference_graph.go`, `llm_inference_service_types.go` (LLMInferenceService), `python/kserve/kserve/model_server.py`, `model.py`, `protocol/rest/v2_endpoints.py` (Open Inference Protocol v2), `protocol/rest/openai/endpoints.py`, `python/sklearnserver/sklearnserver/model.py`.
- **arm64:** `kserve/kserve-controller:v0.21.0` is multi-arch (amd64, arm64, arm/v7, ppc64le, s390x). PyPI `kserve` 0.21.0 needs py `<3.14,>=3.10`.
- **Take:** the **Open Inference Protocol v2** request/response shape for the Aegis Gateway's classical-model route (`/v2/models/{name}/infer`), so serving backends stay swappable. The `python/kserve` ModelServer can run without k8s, but adds a third serving stack, so do not adopt it now.
- **Weaknesses:** needs k8s plus Knative or raw deployments plus Istio/Gateway API, too heavy for 16 GB.

## 6. flyteorg/flyte: REJECTED (reference for durable task semantics only)

- **Pin:** repo `v2.0.59`, 2026-12-08; SDK `flyte` 2.17.0 (PyPI 2026-12-10). Apache-2.0.
- Flyte 2 is GA (README). The main branch is the v2 Go backend: `runs/`, `actions/`, `executor/`, `manager/`, `cache_service/`, `flyteidl2/`. Local use goes through "Devbox"; the backend is k8s-oriented. The image `cr.flyte.org/flyteorg/flyte-binary:v2.0.59` could not be inspected (UNVERIFIED tag).
- It overlaps training-pipeline orchestration, which is out of the Aegis scope. Reject.

## 7. dstackai/dstack: ARCHITECTURAL REFERENCE (strongest one for the Reconciler). License caution.

- **Pin:** `0.22.11`, 2026-12-10. **MPL-2.0** (`LICENSE.md`): weak, file-level copyleft. Copying a file means that file stays MPL-2.0 with its source available and its header kept. **Reimplement; do not copy.** If any file is ever copied, keep it as a separate MPL file with its notice.
- **arm64:** `dstackai/dstack:0.22.11` ships amd64 and arm64.
- **The pattern Aegis needs, verified in `src/dstack/_internal/server/background/pipeline_tasks/base.py`:**
  - `PipelineItem` has `lock_expires_at` and `lock_token: uuid` (L33-41).
  - A `Pipeline` holds a Fetcher, Workers and a Heartbeater (L52-147).
  - The Heartbeater extends `lock_expires_at` before expiry and untracks items whose lease expired (L189-215). Updates are filtered by `id == item.id AND lock_token == item.lock_token`, which is the **fencing token**.
  - The fetch query (`volumes.py:162-164`): `ORDER BY last_processed_at ASC LIMIT n FOR UPDATE SKIP LOCKED KEY SHARE OF <table>`. Every write-back is guarded by `lock_token ==` (L233-266).
  - Per-resource pipelines: `jobs_submitted.py`, `jobs_running.py`, `jobs_terminating.py`, `fleets.py`, `gateways.py`, `orphan_cleanup.py`.
- Its gateway/service model (`gateways.py`, `service_router_worker_sync.py`) is a reference for gateway-replica sync.
- **Verdict:** copy the design (lease, token fencing, heartbeat, `last_processed_at` fairness, orphan cleanup), not the code.

## 8. argoproj/argo-rollouts: ARCHITECTURAL REFERENCE (Release Engine gates and rollout)

- **Pin:** `v1.11.0`, 2026-12-09. Apache-2.0. `quay.io/argoproj/argo-rollouts:v1.11.0` ships amd64 and arm64.
- **Files:** `pkg/apis/rollouts/v1alpha1/analysis_types.go` (AnalysisTemplate, AnalysisRun, Metric with `successCondition`/`failureCondition`/`failureLimit`/`inconclusiveLimit`/`count`/`interval`), `pkg/apis/rollouts/v1alpha1/types.go` (canary steps: setWeight, pause, analysis; abort), `analysis/analysis.go` (the measurement loop), `rollout/canary.go`, `rollout/bluegreen.go`, `rollout/analysis.go`, `utils/analysis/helpers.go`, `metricproviders/{prometheus,job,web}/`.
- **Take:** the tri-state gate outcome (Successful/Failed/Inconclusive, where Inconclusive means pause and ask a human), measurement counts and limits, a step list with weights, and abort that reverts to stable. Port these semantics into Python release-plan steps.
- **Weakness:** k8s-only controller. Do not run it.

## 9. temporalio/temporal + temporalio/sdk-python: DEFERRED

- **Pin:** server `v1.32.3` (2026-12-07; 1.31.6 and 1.30.10 are patch lines). SDK `1.38.0` (2026-12-09, py >=3.11, arm64 wheels with the Rust core). Both MIT.
- **arm64:** `temporalio/server`, `auto-setup` and `admin-tools` are multi-arch (checked at 1.29.1 / latest; the 1.32.3 tag was not inspected).
- **Dev:** `temporalio.testing.WorkflowEnvironment.start_local(...)` downloads a dev server (`temporalio/testing/_workflow.py:80-102`).
- **Cost for Aegis:** a separate cluster (frontend, history, matching, worker; its own Postgres schema), deterministic-workflow constraints, a second source of truth beside Postgres, and about 1 GB or more RAM in compose (UNVERIFIED figure). It breaks "PostgreSQL authoritative for Aegis state".

## 10. fastapi/full-stack-fastapi-template: SELECTIVE PATTERN REUSE (MIT, attribution)

- **Pin:** `0.12.0`, 2026-08-12. MIT: keep the copyright notice in any file that is substantially copied (add `THIRD_PARTY_NOTICES.md`).
- **Backend (verified paths):** `backend/app/core/security.py` (pyjwt HS256, `pwdlib` with Argon2 plus a bcrypt fallback, `verify_and_update` for rehash), `backend/app/core/config.py` (pydantic-settings), `backend/app/core/db.py`, `backend/app/api/deps.py` (typed `Annotated` deps such as SessionDep/CurrentUser), `backend/app/api/routes/{login,users,utils,private}.py`, `backend/app/alembic/env.py`, `backend/app/backend_pre_start.py` (tenacity DB wait), `backend/Dockerfile`.
- **Backend deps:** `fastapi[standard]>=0.141.1`, `sqlmodel>=0.0.39`, `alembic`, `psycopg[binary]>=3.3.4`, `pyjwt>=2.13`, `pwdlib[argon2,bcrypt]>=0.3`, `sentry-sdk`.
- **Frontend:** React ^19.2.8, TanStack Router/Query/Table, Tailwind 4, Vite 8, zod 4, react-hook-form, `@hey-api/openapi-ts` 0.97.3 (`frontend/openapi-ts.config.ts`, generated `frontend/src/client/`), Playwright 1.62.1.
- **Take:** pre-start wait, the security module, the deps pattern, the openapi-ts generated client, and the Playwright setup. **Skip:** SQLModel (use SQLAlchemy 2 typed models; Aegis needs `FOR UPDATE SKIP LOCKED`, partial indexes and JSONB, which SQLModel hides), the items/emails/Sentry scaffolding, and the `crud.py` style. This is consistent with the existing decision.

---

## Overlooked candidates (only those that change a decision)

| Candidate | Evidence | Effect on decision |
|---|---|---|
| **DBOS Transact** (`dbos` 3.7.0, MIT core, 2026-11-24) | Postgres-only durable workflows as a library (`dbos/_sys_db_postgres.py`, `_queue.py`, `_recovery.py`). **Open-core:** `dbos/_enterprise.py` gates AUTO_UPGRADE, SHARDING, SUSPEND, EXTERNAL_STORAGE and WORKFLOW_ARCHIVE behind the proprietary `dbos-enterprise` (conductor-license forbids circumvention). | The best off-the-shelf fit if a library is wanted; it keeps Postgres authoritative. Still not recommended for Phase 2 (see recommendations.md): it owns its own system schema and step-replay semantics, which hides the Reconciler logic Aegis wants to own. |
| **procrastinate** 3.12.0 (MIT) / **pgqueuer** 2.3.1 (MIT) | Postgres job queues (LISTEN/NOTIFY plus SKIP LOCKED). | Optional replacement for Redis-backed task dispatch; not needed if the ops table is the queue. |
| **Hatchet** (MIT, server plus sdk 2.0.3) | Separate Go server. | Same objection as Temporal (extra service). Reject. |
| **Restate** | `LICENSE` = **Business Source License 1.1**. | Reject (non-OSI). |
| **LiteLLM** 1.113.2 (MIT, except `litellm/enterprise/` under a separate license) | **Two PyPI/Docker supply-chain compromises in 2026:** 1.82.7/1.82.8 (2026-03-24) and 1.107.0 including `latest` images (2026-10-21) (docs.litellm.ai/blog/security-update-march-2026, /security-incident-oct-21-2026). | Changes "LiteLLM selectively": **do not import it in the Gateway process**, which holds provider keys. Either write thin httpx adapters (OpenAI-compatible plus Anthropic covers Ollama, vLLM, LM Studio and most providers) or isolate LiteLLM in a sidecar pinned by hash and image digest with no access to Aegis secrets. |
| **MLflow pyfunc scoring server** | `mlflow/pyfunc/scoring_server/__init__.py:445` (FastAPI). | Fallback serving path if BentoML stalls; no new dependency. |
| **LitServe** 0.2.19 (Apache-2.0, 2026-09-09) | Lightweight FastAPI-based serving. | Second fallback; not needed now. |
| **in-toto / SLSA provenance** (`in-toto` 3.1.0, Apache-2.0) | Attestation format. | Shape the Aegis release manifest as an **in-toto Statement v1** (subject = digests, predicate = Aegis release). This is cheap, adds no runtime dependency (emit the JSON yourself), and makes signing possible later. |
| **OpenLineage** 1.56.0 (Apache-2.0) | Lineage events. | Deferred; the Flight Recorder can export to it later. |
| **Cedar** (`cedarpy` 4.12.2) / **OpenFGA** (sdk 0.11.0, Apache-2.0) | Policy engines. | Deferred. Version the gate policies as data in Postgres first; Cedar is the candidate when ABAC is needed (embedded, no server). OpenFGA needs a server. |
| Ray Serve / Triton / Envoy AI Gateway / Portkey | Not inspected in source. | No change: too heavy for 16 GB, or they duplicate the Aegis Gateway. UNVERIFIED beyond general knowledge. |
