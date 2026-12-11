# Project status

Updated 2026-12-11.

## Done
- Phase 0: research (`docs/research/`), ADR 0001, domain model (`backend/src/aegis/models.py`), provider contracts, vertical-slice doc.
- Phase 1 backend: train (MLflow, skops) → evaluate + gates → immutable release → digest-bound approval → verified BentoML deploy → gateway predict; rollout, duplicate no-op, rollback. 17 tests on real Postgres/MLflow/BentoML (`uv run pytest -m "slow or not slow"`).

## In progress
- Workstream B: Terraform for Azure (validate/plan only, no apply) in a worktree.

## Next
1. Web console (E), 2. durable worker + reconciler (C), 3. C-MAPSS / Volve / small LLM workloads (D), 4. independent review (F).

## Known limitations
- Train/evaluate/deploy run synchronously in the API (Phase 2 worker).
- Local provider tracks processes by pid; pid reuse after a crash could target a foreign process (`shortcut:` in `local_bento.py`).
- A superseded deploy can leave its process running until the reconciler exists.
- Serving processes run as the host user with no sandbox; `manifest.serving.image` is null until Phase 3.
- Gateway: no rate limits, token accounting or circuit breaker yet.
- No metric in this repo is a benchmark; the only numbers are test-set scores on breast_cancer.
