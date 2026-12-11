# AGENTS.md — AEGIS ML

Shared contract for every agent (Claude, Codex, subagents) working in this repo.

## Ownership (one agent per worktree, branch `agent/<task>`)
| Area | Path | Owner |
|---|---|---|
| Control plane (domain, API, services, providers) | `backend/src/aegis/` | integrator (main session) |
| Durable ops / reconciler | `backend/src/aegis/ops/` | workstream C |
| Demo workloads (C-MAPSS, Volve, LLM) | `workloads/` | workstream D |
| Console | `frontend/` | workstream E |
| Infra (compose profiles, k3d, Helm, Terraform) | `infra/`, `compose*.yml` | workstream B |
| Research | `docs/research/` | workstream A |
| Reviews | `docs/reviews/` | workstream F |

Never edit another area's files. Propose changes to a contract in `docs/adr/` and leave a note in `PROJECT_STATUS.md`.

## Invariants (do not break)
1. PostgreSQL is authoritative for Aegis state. Redis = rate limits, caches, wakeups only.
2. Every tenant-owned row carries `org_id` and `project_id`; composite FKs pin children to their parent's org/project. Cross-tenant reads return 404.
3. Releases are immutable (DB trigger). Approvals bind `(release, environment, manifest_digest, policy_version)`. Anything that changes a release input means a new release.
4. Audit events are append-only (DB trigger). Every state-changing service call writes one, including denials.
5. Route handlers call services, never the DB directly. No f-string SQL. No `print()`.
6. At-least-once execution with idempotent external effects. Never claim exactly-once.
7. No billable cloud resources and no `git push` without explicit user approval.
8. Untrusted artifacts: only models trained by Aegis are loaded (pickle = code execution). No user model upload until sandboxing exists.

## Commands
- Postgres: `docker compose up -d --wait` (port 55432; DBs `aegis`, `aegis_test`)
- Backend: `cd backend && uv run pytest` (fast) / `uv run pytest -m slow` (starts BentoML)
- Lint: `cd backend && uv run --with ruff ruff check src tests`

## Roadmap
Work comes from `docs/roadmap/` (overview in `ROADMAP.md`; one prompt per step in `prompts/phase-N.md`, conventions in `prompts/README.md`). Read only the prompt you run.

## Status
Read only the section you need in `PROJECT_STATUS.md` (grep `^## `).

## Decisions agents must respect (2026-12-11)
- Do not import LiteLLM into any process holding secrets (ADR 0001).
- BentoML stays behind `DeploymentProvider`; do not call it outside `providers/` and `serving/`.
- Aegis computes its own sha256 digests; never trust MLflow dataset digests.
