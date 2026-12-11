# Project status

Updated 2026-12-11.

## Done
- Phase 0: research (`docs/research/`), ADR 0001, domain model (`backend/src/aegis/models.py`), provider contracts, vertical-slice doc.
- Phase 1 backend: train (MLflow, skops) → evaluate + gates → immutable release → digest-bound approval → verified BentoML deploy → gateway predict; rollout, duplicate no-op, rollback. 17 tests on real Postgres/MLflow/BentoML (`uv run pytest -m "slow or not slow"`).

- Workstream B: Azure Container Apps Terraform (`infra/terraform/`), `validate.sh` + 5 mocked `terraform test`s pass. Never planned/applied; est. ~$35/mo typical, ~$80 worst (`docs/runbooks/azure-dev.md`). Apply needs explicit user approval.

## In progress
- E console, C durable ops (worktrees), F review.

## Cloud prerequisites (before any Azure plan)
- MLflow tracking URI configurable; MLflow as its own app on Postgres + blob artifacts via managed identity (env `AEGIS_ARTIFACT_BLOB_ENDPOINT/CONTAINER` already set by Terraform, not yet read).
- Model images: `bentoml containerize` → ACR immutable tag, pushed by CI (apps' identity is pull-only).
- Dedicated Postgres role + per-app identities; remote Terraform state.

## Next
1. Web console (E), 2. durable worker + reconciler (C), 3. C-MAPSS / Volve / small LLM workloads (D), 4. independent review (F).

## Known limitations
- Composite FKs missing on `deployments.observed_release_id`, `deployment_revisions`, `evaluations.baseline_release_id` (review F #6); migration 0003 after the ops merge.
- Train/evaluate/deploy run synchronously in the API (Phase 2 worker).
- Local provider tracks processes by pid; pid reuse after a crash could target a foreign process (`shortcut:` in `local_bento.py`).
- A superseded deploy can leave its process running until the reconciler exists.
- Serving processes run as the host user with no sandbox; `manifest.serving.image` is null until Phase 3.
- Gateway: no rate limits, token accounting or circuit breaker yet.
- No metric in this repo is a benchmark; the only numbers are test-set scores on breast_cancer.
