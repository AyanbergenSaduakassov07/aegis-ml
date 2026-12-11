# Project status

Updated 2026-12-11.

## Done
- Phase 0: research (`docs/research/`), ADR 0001, domain model (`backend/src/aegis/models.py`), provider contracts, vertical-slice doc.
- Phase 1 backend: train (MLflow, skops) → evaluate + gates → immutable release → digest-bound approval → verified BentoML deploy → gateway predict; rollout, duplicate no-op, rollback. 17 tests on real Postgres/MLflow/BentoML (`uv run pytest -m "slow or not slow"`).

- Workstream B: Azure Container Apps Terraform (`infra/terraform/`), `validate.sh` + 5 mocked `terraform test`s pass. Never planned/applied; est. ~$35/mo typical, ~$80 worst (`docs/runbooks/azure-dev.md`). Apply needs explicit user approval.

- Review F: 2 HIGH + 4 MEDIUM fixed with regression tests (60fe7b2); composite tenant FKs completed in migration 0003 (0001's baseline FK had silently never been created).
- Workstream C: Postgres operations queue — idempotent enqueue, SKIP LOCKED claims, fencing tokens, backoff→dead, worker with heartbeat + graceful SIGTERM, reconciler enqueue (`docs/architecture/durable-ops.md`). 31 tests total.

- Workstream E: operator console (`frontend/`, React 18 + TanStack Query + Tailwind 4, typed OpenAPI client); 6 Playwright tests drive the full lifecycle against the real API (`docs/runbooks/frontend.md`).

## In progress
- Wire train/evaluate/deploy as worker handlers; timer for `enqueue_drifted`; `deployment.reconcile` handler. Handlers with external effects must check `job.lease_lost`/fencing token.

## Cloud prerequisites (before any Azure plan)
- MLflow tracking URI configurable; MLflow as its own app on Postgres + blob artifacts via managed identity (env `AEGIS_ARTIFACT_BLOB_ENDPOINT/CONTAINER` already set by Terraform, not yet read).
- Model images: `bentoml containerize` → ACR immutable tag, pushed by CI (apps' identity is pull-only).
- Dedicated Postgres role + per-app identities; remote Terraform state.

## Next
Full plan to v1.0 with one prompt per step: `docs/roadmap/ROADMAP.md` (prompts in `docs/roadmap/prompts/phase-N.md`, grep `^### P<id>`). Next up: P1.1 follow-ups, P1.2, then P2.1.

## Known limitations
- Member 403 on project create is not audited (`require_role` instead of `deny()`); audit outcome filter is client-side; console e2e teardown pkills BentoML (no delete API). All in P1.1.
- Train/evaluate/deploy run synchronously in the API (Phase 2 worker).
- Local provider tracks processes by pid; pid reuse after a crash could target a foreign process (`shortcut:` in `local_bento.py`).
- A superseded deploy can leave its process running until the reconciler exists.
- Serving processes run as the host user with no sandbox; `manifest.serving.image` is null until Phase 3.
- Gateway: no rate limits, token accounting or circuit breaker yet.
- No metric in this repo is a benchmark; the only numbers are test-set scores on breast_cancer.
