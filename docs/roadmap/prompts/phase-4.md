# Phase 4 — observability, evidence and benchmarks

Exit: one trace spans console → API → gateway → model server; the Flight Recorder replays an incident from a hash-chained log; Benchmark Lab stores reproducible configs and raw k6 results; gates include latency and drift.

### P4.1 OpenTelemetry end to end
- **Owner / branch:** integrator · `agent/otel` · **Needs:** P2.2 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. OTel SDK in api and worker: FastAPI, SQLAlchemy, httpx, redis instrumentation;
   operation spans link to the enqueuing request (store traceparent on the operation row).
2. Gateway propagates traceparent to the model server; BentoML service creates a child
   span around predict.
3. `obs` compose profile / Helm values: OTel Collector → a light trace backend (Jaeger
   all-in-one or Grafana Tempo; pick by measured memory, record in ADR 0005).
4. Console shows trace id on predictions and links to the backend UI when configured.
Acceptance: a test makes one predict call and asserts, via the backend's query API,
one trace containing api → gateway → model-server spans. Acceptance scenario proven:
end-to-end inference tracing.
```

### P4.2 Metrics and dashboards
- **Owner / branch:** B · `agent/metrics` · **Needs:** P4.1 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Prometheus metrics: gateway request rate/latency histograms/errors per project and
   deployment, rate-limit rejections, Redis degradation counter, operation queue depth /
   age / dead count, reconcile drift count, circuit-breaker state.
2. Prometheus + Grafana in the `obs` profile; dashboards as JSON in
   infra/observability/dashboards (provisioned, not hand-made in the UI).
3. Alert rules: dead ops > 0, drift older than N minutes, p95 latency over SLO.
4. Console: deployment page shows live p50/p95 and error rate from the API (which queries
   Prometheus); hidden when Prometheus is not configured — never placeholder numbers.
Acceptance: under the P4.4 load script the dashboard and API return non-empty series;
alert fires on a forced dead op (test via Prometheus API).
```

### P4.3 Flight Recorder
- **Owner / branch:** integrator · `agent/flight-recorder` · **Needs:** — · **Model:** Opus

```
Follow the standard preamble and finish. Read backend/src/aegis/audit.py and the
audit_events model/trigger in migration 0001.
1. Hash chain per org: each event stores prev_hash and hash =
   sha256(prev_hash || canonical_json(event)); insertion serialized per org (advisory
   lock); append-only trigger stays.
2. Record operational events too: operation state changes, provider observations,
   drift, rate-limit degradation, k8s events for Aegis-owned objects (worker watch).
3. `GET /incidents/replay?from&to&deployment_id` returns the ordered evidence;
   `aegis audit verify` CLI recomputes the chain and reports the first broken link.
4. Console: deployment timeline (React Flow or a plain timeline — choose the simpler one
   that reads well) with desired/observed transitions and linked operations.
Acceptance: altering any row via superuser SQL (bypassing the trigger) is detected by
verify; replay of a forced failed rollout shows the cause chain in order.
```

### P4.4 Benchmark Lab
- **Owner / branch:** D · `agent/benchmark-lab` · **Needs:** P4.1, P3.1 · **Model:** Opus

```
Follow the standard preamble and finish.
1. `benchmark_configs` (immutable, digest) and `benchmark_runs` (raw results path +
   summary) tables; a config = release + deployment profile + k6 scenario + duration +
   hardware descriptor captured automatically (CPU model, cores, memory, OS, versions).
2. Op `benchmark.run`: starts the deployment if needed, runs k6 (constant-arrival-rate,
   warm-up excluded), collects p50/p95/p99, throughput, error rate, container CPU/memory
   (docker stats / metrics API), deployment and recovery time; stores raw k6 JSON.
3. docs/benchmarks/methodology.md: what is measured, how, known noise sources on a
   laptop, and that numbers are only comparable on the same hardware descriptor.
4. Console: run list, run detail with distributions, compare two runs.
Acceptance: two runs of the same config store both raw files and summaries; console shows
only stored results. Acceptance scenario proven: load testing.
```

### P4.5 Drift detection
- **Owner / branch:** D · `agent/drift` · **Needs:** P4.3 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Gateway samples inputs/outputs (configurable rate, per project opt-in, PII note in
   threat model) into a bounded Postgres table with retention.
2. Op `drift.check` per deployment: PSI per feature and on predictions against the
   release's training reference (stored at release time as binned histograms in the
   manifest-referenced artifact — not raw data).
3. Drift above threshold → Flight Recorder event + alert; optional gate for the next
   release ("baseline drift acknowledged").
Acceptance: synthetic shifted traffic raises drift; unshifted traffic stays below
threshold (fixed seeds); reference histograms are covered by the release digest.
```

### P4.6 Tri-state gates with performance and cost thresholds
- **Owner / branch:** integrator · `agent/gates-v2` · **Needs:** P4.4 · **Model:** Opus

```
Follow the standard preamble and finish. Read services/lifecycle.py gates and
services/releases.py.
1. Gate result: pass | fail | inconclusive. Inconclusive (e.g. benchmark variance too
   high, sample too small) requires a human override that is an audited, digest-bound
   decision like an approval.
2. New gates: p95 latency ≤ budget and cost per 1k requests ≤ budget from a benchmark run
   bound to this release; regression vs the current production release.
3. Policy as a versioned YAML file in the repo whose digest is the policy_version (replaces
   the hand-bumped string); changing the file invalidates approvals automatically.
Acceptance: inconclusive blocks release until override; override audited; policy file
edit invalidates existing approvals (extends the existing test).
```

### P4.7 Pareto selection
- **Owner / branch:** D · `agent/pareto` · **Needs:** P4.6 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Given benchmark runs for candidate releases × deployment profiles, compute the Pareto
   front over (quality ↑, p95 ↓, cost ↓); dominated candidates are explained.
2. API + console scatter (ECharts) of real runs only, front highlighted; "propose
   release" creates a normal release — never auto-approves.
Acceptance: unit tests on the front computation (Hypothesis: no front member is dominated;
every non-member is dominated by some member).
```

### P4.8 Phase 4 review gate
- **Owner / branch:** F · `agent/review-phase-4` · **Needs:** P4.1–P4.7 · **Model:** Opus
- Run the review gate prompt with N = 4. Focus: hash-chain concurrency, benchmark reproducibility claims, PII in sampled traffic.
