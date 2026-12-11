# Adoption matrix

Ranked by impact on Aegis. Verified 2026-12-11; evidence is in `upstream-foundations.md`. Complexity: L/M/H = integration effort for Aegis.

| # | Repo | Decision | Aegis module | Pinned version (date) | License | arm64 | Cx | Rationale |
|---|---|---|---|---|---|---|---|---|
| 1 | mlflow/mlflow | **Dependency** (`mlflow-skinny` in API/worker; full `mlflow` server container) | Release Engine input, Benchmark Lab logging | v3.18.1 (2026-12-09) | Apache-2.0 | yes (ghcr multi-arch) | L | Registry/aliases/LoggedModel/evaluate verified. Aliases are a projection of Aegis state. Its dataset digest is weak (first 10k rows, md5), so Aegis hashes itself. |
| 2 | bentoml/BentoML | **Dependency behind a `ServingBackend` adapter** | Reconciler effect target | v1.4.40 (2026-10-23) | Apache-2.0 | yes (pure wheel) | M | `bentoml.mlflow.import_model` plus `bentos.build` plus `HTTPServer` verified. **Risk:** acquired by Modular in Feb 2026, commit rate down about 7x. Keep it swappable. |
| 3 | dstackai/dstack | **Architectural reference** (do not copy code) | Reconciler | 0.22.11 (2026-12-10) | **MPL-2.0** (file-level copyleft) | yes | — | Production lease, fencing-token, heartbeat and SKIP LOCKED pipeline (`background/pipeline_tasks/base.py`). The best match for the Phase 2 design. |
| 4 | argoproj/argo-rollouts | **Architectural reference** | Release Engine (gates, canary steps, abort/rollback) | v1.11.0 (2026-12-09) | Apache-2.0 | yes | — | Successful/Failed/Inconclusive analysis, failure and inconclusive limits, step lists. Port the semantics, not the controller. |
| 5 | fastapi/full-stack-fastapi-template | **Selective code reuse** (patterns plus small files, with attribution) | API skeleton, auth, console | 0.12.0 (2026-08-12) | MIT | n/a | L | Security module, deps, pre-start, openapi-ts client, Playwright. Skip SQLModel (it hides SKIP LOCKED, JSONB and partial indexes). |
| 6 | kserve/kserve | **Architectural reference** (API contract); deferred for the k8s phase | Gateway (OIP v2 shape), Edge (later) | v0.21.0 (2026-09-25) | Apache-2.0 | yes (multi-arch) | H (if run) | Adopt the Open Inference Protocol v2 payload shape; do not run k8s on 16 GB. |
| 7 | temporalio/temporal + sdk-python | **Deferred** | Reconciler (alternative) | server v1.32.3 (2026-12-07); SDK 1.38.0 (2026-12-09) | MIT | yes | H | Second source of truth, an extra cluster and determinism constraints. Revisit only if multi-day human-in-the-loop sagas outgrow the ops table. |
| 8 | zenml-io/zenml | **Architectural reference** | Release manifest binding (Model Control Plane) | 0.99.0 (2026-11-19) | Apache-2.0 (dashboard repo **unlicensed**; RBAC/Pro feature-gated; CLA) | wheel yes; server image UNVERIFIED | — | A competing control plane. Borrow the model-version-to-artifact/run link model only. |
| 9 | flyteorg/flyte | **Rejected** | — | v2.0.59 (2026-12-08); SDK 2.17.0 | Apache-2.0 | UNVERIFIED | H | Pipeline orchestration is out of scope; k8s backend. |
| 10 | mlrun/mlrun | **Rejected** | — | 1.13.0 (2026-11-04); 1.14.0-rc10 | Apache-2.0 | **amd64 only** image | H | **requires_python <3.12** conflicts with the Python 3.12 decision; k8s/Nuclio. |

## Overlooked candidates

| Candidate | Decision | Aegis module | Version | License | arm64 | Cx | Rationale |
|---|---|---|---|---|---|---|---|
| in-toto Statement v1 (format only) | **Adopt the format, no dependency** | Release Engine manifest | spec v1; `in-toto` 3.1.0 | Apache-2.0 | yes | L | A standard, signable manifest envelope. Emit the JSON yourself. |
| MLflow pyfunc scoring server | **Fallback serving backend** | Reconciler effect target | (in MLflow 3.18.1) | Apache-2.0 | yes | L | Second `ServingBackend` implementation; zero new dependencies. |
| DBOS Transact | **Deferred** (the alternative to the own ops table) | Reconciler | 3.7.0 (2026-11-24) | MIT core plus **proprietary enterprise features** | yes | M | Postgres-only and a library, but open-core gating, and it hides the reconciler semantics Aegis is meant to own. |
| procrastinate / pgqueuer | **Deferred** | Worker dispatch | 3.12.0 / 2.3.1 | MIT | yes | L | Only if the ops table needs LISTEN/NOTIFY wakeups beyond a simple `NOTIFY`. |
| LiteLLM | **Rejected in-process**; optional isolated sidecar pinned by digest | Gateway | 1.113.2 | MIT (plus enterprise dir) | yes | M | Two 2026 supply-chain compromises (1.82.7/8, 1.107.0). The Gateway holds provider keys. |
| Cedar (`cedarpy`) | **Deferred** | Policy for gates/approvals | 4.12.2 | Apache-2.0 (UNVERIFIED for cedarpy) | yes | M | Embedded ABAC if policy-as-data outgrows SQL rules. |
| OpenFGA | **Rejected for now** | AuthZ | sdk 0.11.0 | Apache-2.0 | yes | H | Needs a server; project-scoped RBAC in Postgres suffices. |
| OpenLineage | **Deferred** | Flight Recorder export | 1.56.0 | Apache-2.0 | yes | L | An export target later. |
| LitServe | **Deferred** | Serving fallback #2 | 0.2.19 | Apache-2.0 | yes | L | Only if both BentoML and the MLflow server are unsuitable. |
| Hatchet | **Rejected** | — | sdk 2.0.3 | MIT | yes | H | Extra server, same objection as Temporal. |
| Restate | **Rejected** | — | — | **BSL 1.1** | — | — | Non-OSI license. |
| Ray Serve / Triton / Envoy AI Gateway / Portkey | **Rejected** (not source-inspected) | — | — | various | — | H | Too heavy for 16 GB, or they duplicate the Gateway. |

## License obligations checklist

- **Apache-2.0** (MLflow, BentoML, KServe, Argo, ZenML, Flyte, MLRun): none of the inspected repos ships a NOTICE file at the inspected refs. For any copied file, keep its license header, state your modifications, and add an entry to `THIRD_PARTY_NOTICES.md`. Using them as dependencies needs nothing beyond keeping their LICENSE in distributions.
- **MIT** (template, Temporal, DBOS core, LiteLLM core): keep the copyright and permission notice with copied code.
- **MPL-2.0** (dstack): copied files stay MPL with source available. Policy: no copying.
- **Unlicensed** (zenml-dashboard): copying is forbidden.
- **Proprietary/BSL** (dbos-enterprise, litellm/enterprise, Restate): never install or depend on them.
