# AEGIS ML

Self-hostable control plane for deploying, evaluating and governing ML models: every release is an immutable, digest-bound manifest; approvals bind to that digest and the policy version; deploys re-verify the exact bytes before serving.

Built on pinned upstreams (MLflow, BentoML, FastAPI, PostgreSQL) — see [NOTICE](NOTICE) and [ADR 0001](docs/adr/0001-control-plane-on-upstreams.md).

## Status
Phase 1 vertical slice works end to end: train (MLflow, skops) → quality gates → release → approval (separation of duties) → verified BentoML deploy → gateway predict, with rollout, rollback and revision fencing. See [PROJECT_STATUS.md](PROJECT_STATUS.md) and [known limitations](PROJECT_STATUS.md#known-limitations).

## Run locally
```bash
docker compose up -d postgres
cd backend
uv sync
uv run alembic upgrade head
uv run aegis bootstrap --org demo --email admin@demo --role admin   # prints an API key
uv run uvicorn aegis.api.app:app --port 8000
uv run pytest -m "slow or not slow"   # real Postgres + MLflow + BentoML
```

Docs: [vertical slice](docs/architecture/vertical-slice.md) · [threat model](docs/security/threat-model.md) · [research](docs/research/) · [Azure runbook](docs/runbooks/azure-dev.md) (Terraform is validate-only; nothing is provisioned).
