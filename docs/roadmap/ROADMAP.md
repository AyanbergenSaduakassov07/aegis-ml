# AEGIS ML roadmap

From the current state (2026-12-11) to v1.0. Each step is a self-contained prompt in
`docs/roadmap/prompts/phase-N.md`. Look a prompt up by its id with
`grep -n '^### P2.3' docs/roadmap/prompts/*.md` and read only that section.

## Where we are

| Phase | Scope | State |
|---|---|---|
| 0 | Research, ADR 0001, domain model, provider contracts | Done |
| 1 | Vertical slice: train → MLflow → evaluate → release → approve → BentoML → gateway → console | Backend done (31 tests). Console (workstream E) in its worktree |
| 2 | Durable execution, Redis, reconciliation, failure recovery | Queue + worker + reconciler-enqueue done; handlers not wired |
| 3 | Images, CI, k3d, Helm, Kubernetes provider | Not started |
| 4 | Observability, Flight Recorder, Benchmark Lab, drift, richer gates | Not started |
| 5 | Azure Container Apps via Terraform (AKS advanced) | Terraform written and validated, never planned/applied |
| 6 | LLMOps gateway, RAG, OIDC, hardening, cost, industrial workloads | Not started |
| 7 | Argo Rollouts, GitOps, remote vLLM, KServe, Aegis Edge | Not started |
| 8 | Acceptance run on real infra, independent review, v1.0 release | Not started |

## Principles every prompt inherits

1. **Working software per prompt.** Each prompt ends with passing tests, a commit and a `PROJECT_STATUS.md` line. No prompt is "write a plan".
2. **Smallest complete change.** Reuse upstreams through supported APIs; original engineering goes into release governance, reconciliation, fencing, gates and evidence.
3. **Measured, never invented.** No number appears in docs or the console unless a test or benchmark produced it; demo data is labelled as such.
4. **Postgres is authoritative.** Redis holds rate limits, caches and wake-up hints only, and losing it must never lose deployment state.
5. **At-least-once, fenced.** Every external effect is idempotent and checks its fencing token. Never claim exactly-once.
6. **16 GB laptop.** One execution profile at a time: native, compose, k3d, observability, Azure, remote GPU.
7. **User gates.** No billable resource, `terraform apply`, paid API key use or push without the user's explicit approval at that moment. Prompts marked 🔒 stop at the gate.

## Phase plan

### Phase 1 — close the slice
Exit: a person can drive train → release → approve → deploy → predict from the console against the real API; Playwright covers it.
- P1.1 Merge and verify the console (E)
- P1.2 MLflow alias projection + in-toto-shaped manifest (`aegis.release/v2`)
- P1.3 Phase 1 review gate

### Phase 2 — durable execution and recovery
Exit: train/evaluate/deploy run as worker operations; killing the worker mid-deploy converges after restart; duplicate requests are no-ops; Redis outage degrades rate limiting only.
- P2.1 Train/evaluate as operations, API returns operation ids
- P2.2 Deploy as a fenced operation + `deployment.reconcile` handler + reconciler loop
- P2.3 Crash-recovery and duplicate-request tests (real worker processes)
- P2.4 Deterministic provider identifiers; remove pid-reuse risk
- P2.5 Redis: token-bucket rate limits, wake-up hints, outage test
- P2.6 Compose profiles + MLflow server on Postgres
- P2.7 Operations API and console view (queued / running / dead, retry)
- P2.8 Phase 2 review gate

### Phase 3 — containers and Kubernetes
Exit: every release carries an image digest; CI builds multi-arch images; k3d runs Aegis via Helm; `KubernetesProvider` deploys, probes, limits and rolls back; a Kubernetes API outage mid-deploy converges.
- P3.1 `bentoml containerize` → image digest in the manifest; serving moves into containers
- P3.2 GitHub Actions CI: lint, tests with Postgres service, multi-arch build, Trivy, SBOM
- P3.3 k3d profile + Helm chart for api / worker / mlflow / postgres / redis
- P3.4 `KubernetesProvider` with namespaced least-privilege RBAC
- P3.5 Kubernetes rollback, probes, resource limits; API-interruption test
- P3.6 NetworkPolicies, Pod Security `restricted`, no Docker socket anywhere
- P3.7 Phase 3 review gate

### Phase 4 — observability, evidence, benchmarks
Exit: one trace spans console → API → gateway → model server; the Flight Recorder replays an incident from a hash-chained log; Benchmark Lab stores reproducible configs and raw k6 results; gates include latency and drift.
- P4.1 OpenTelemetry end to end + optional trace backend profile
- P4.2 Prometheus metrics + Grafana dashboards (optional profile)
- P4.3 Flight Recorder: hash-chained event log, incident replay API + console timeline
- P4.4 Benchmark Lab: k6 harness, stored configs, raw results, methodology doc
- P4.5 Drift detection on gateway traffic (PSI/KS) with a drift gate
- P4.6 Tri-state gates (pass / fail / inconclusive) with latency and cost thresholds
- P4.7 Pareto selection across benchmarked candidates
- P4.8 Phase 4 review gate

### Phase 5 — Azure
Exit: a reviewed plan, then (with approval) a dev environment on Container Apps that runs the full lifecycle, with measured cost and a tested teardown.
- P5.1 Cloud prerequisites in code: configurable MLflow URI, blob artifacts via managed identity, DB role, remote state
- P5.2 `AzureContainerAppsProvider`
- P5.3 🔒 Reviewed `terraform plan` + cost estimate → user decision
- P5.4 🔒 Apply dev, run lifecycle smoke test, measure cost, teardown
- P5.5 AKS advanced profile (plan-only unless approved)
- P5.6 Phase 5 review gate

### Phase 6 — LLMOps, identity, hardening, industrial workloads
Exit: the gateway serves an LLM/RAG app with streaming, token accounting, budgets and fallbacks; OIDC login; model servers sandboxed and signed; C-MAPSS and sanitized Volve run through the full lifecycle.
- P6.1 LLM gateway: OpenAI-compatible + Anthropic adapters (httpx), SSE streaming, token accounting, circuit breaker, policy-aware fallback
- P6.2 Small RAG workload + LLM eval gates + prompt-injection test suite
- P6.3 OIDC login (dev Keycloak, Entra ID in Azure) mapped to org/role
- P6.4 Hardening: sandboxed non-root read-only serving, cosign signatures verified at deploy, Key Vault, threat model v2
- P6.5 Cost accounting per project (compute time + tokens) with budgets
- P6.6 NASA C-MAPSS RUL workload
- P6.7 Sanitized Volve hybrid forecaster workload
- P6.8 Phase 6 review gate

### Phase 7 — advanced, each optional and justified by an ADR
Exit: each item either ships behind a provider/profile with tests, or is rejected in an ADR with reasons.
- P7.1 Argo Rollouts canary with analysis tied to Aegis gates (k3d)
- P7.2 GitOps for the platform itself (Argo CD or Flux) on k3d
- P7.3 Remote vLLM inference provider (optional GPU profile, 🔒 if paid)
- P7.4 KServe provider evaluation
- P7.5 Temporal re-evaluation ADR against the measured ops table
- P7.6 Aegis Edge agent prototype: outbound mTLS, scoped desired-state pull
- P7.7 Phase 7 review gate

### Phase 8 — v1.0
Exit: every acceptance scenario has a test against real infrastructure and recorded evidence; independent review findings closed; v1.0 tagged.
- P8.1 Acceptance matrix run with evidence (`docs/acceptance/`)
- P8.2 Independent review: Codex + security reviewer + fresh-eyes ponytail audit
- P8.3 Docs, demo script, README, LICENSE decision (🔒 user picks), tag v1.0

## Acceptance scenarios → where they are proven

| Scenario (directive) | Proven by |
|---|---|
| Complete model lifecycle | `test_lifecycle.py`, `test_serving_e2e.py` (done); k8s in P3.5; Azure in P5.4 |
| Rejection of a degraded model | `test_lifecycle.py` (done) |
| Successful rollback | `test_serving_e2e.py` (done); k8s P3.5; Argo P7.1 |
| Worker crash during deployment | P2.3 |
| Duplicate deployment requests | `test_serving_e2e.py` (done, API); worker-level P2.3 |
| Redis interruption | P2.5 |
| Kubernetes API interruption | P3.5 |
| Cross-tenant access rejection | `test_lifecycle.py` (done); OIDC P6.3 |
| Artifact integrity failure | `test_lifecycle.py` (done); image digest P3.1; signatures P6.4 |
| Approval invalidation | `test_lifecycle.py` (done) |
| Reproducible infrastructure | P3.3 (Helm), P5.3/P5.4 (Terraform) |
| Load testing | P4.4 |
| End-to-end inference tracing | P4.1 |

## Dependency order

```
P1.1 ─ P1.2 ─ P1.3
P2.1 ─ P2.2 ─ P2.3 ─ P2.8      P2.4 (after P2.2)   P2.5, P2.6 (parallel)   P2.7 (after P2.1 + P1.1)
P3.1 ─ P3.3 ─ P3.4 ─ P3.5 ─ P3.6 ─ P3.7          P3.2 (parallel, needs P3.1 for images)
P4.1, P4.2, P4.3 (parallel) ─ P4.4 ─ P4.6 ─ P4.7       P4.5 (after P4.3)
P5.1 ─ P5.2 ─ P5.3 🔒 ─ P5.4 🔒 ─ P5.6                 P5.5 (parallel, plan-only)
P6.1 ─ P6.2 ─ P6.5     P6.3, P6.4, P6.6, P6.7 (parallel)
P7.x independent; P7.1 needs P3.5 + P4.6
P8.1 ─ P8.2 ─ P8.3
```

Phases 2 and 3 are the critical path; Phase 5 can start any time after P3.1 but its 🔒 steps wait for the user. Workloads P6.6/P6.7 can run as early as Phase 2 for portfolio value, because they only need the existing lifecycle.

## How to run a prompt

1. Open a fresh session in the repo (or a worktree: `git worktree add ../aegis-ml-<task> -b agent/<task>`).
2. Paste the prompt block. It names the files to read; nothing else needs loading.
3. The prompt ends with tests, a `PROJECT_STATUS.md` line and a commit on its branch. The integrator merges `agent/*` branches one at a time and runs the full suite on `main`.
4. Review gates (P*.last) run once per phase: `code-reviewer` (Opus) plus the language reviewer, findings fixed with regression tests before the next phase.
