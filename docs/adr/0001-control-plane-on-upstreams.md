# ADR 0001: Original control plane built on pinned upstreams

Status: accepted, 2026-12-11

## Decision
AEGIS ML is a modular monolith written for this project (FastAPI API, separate worker from Phase 2, independent inference processes). It uses upstream projects as libraries and services rather than forking a platform.

| Concern | Choice | Why |
|---|---|---|
| System of record | PostgreSQL 17 | Releases, approvals, deployments and audit live here; MLflow and BentoML state are derived copies |
| Experiment tracking / registry | MLflow 3.18.1 (library) | Mature registry; aliases mirror Aegis state, they are never the authority |
| Model serialization | skops via MLflow | Avoids pickle code execution on load; untrusted artifacts |
| Serving | BentoML 1.4.40 behind `DeploymentProvider` | Fast local path; research found maintenance slowed after the 2026 acquisition, so it stays swappable (MLflow pyfunc server is the fallback) |
| Digests | Aegis-computed sha256 | MLflow's dataset digest is md5 of the first 10k rows; not usable for integrity |
| API skeleton | Own, patterns from full-stack-fastapi-template | Template is single-tenant, SQLModel hides SKIP LOCKED/JSONB, ships extras we don't need |
| LLM gateway | Thin httpx adapters; LiteLLM only as an isolated, digest-pinned sidecar if ever | LiteLLM PyPI/Docker releases were compromised twice in 2026; the gateway process holds provider keys |
| Durable execution | Postgres ops table, `FOR UPDATE SKIP LOCKED` leases + fencing tokens (Phase 2) | Temporal adds a cluster and a second source of truth; at-least-once, never exactly-once |

Evidence: `docs/research/` (upstream-foundations, adoption-matrix, recommendations).

## Consequences
- Every upstream is pinned and listed in `NOTICE`. Design ideas taken from MPL-2.0 code (dstack) are reimplemented, never copied.
- Phase 1 runs train/evaluate/deploy synchronously in the API process; Phase 2 moves them to the worker.
- MLflow fluent APIs use process-global state; acceptable while one request trains at a time, fixed by the worker.
