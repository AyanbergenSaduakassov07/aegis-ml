# Phase 7 — advanced integrations (each optional, each decided by an ADR)

Exit: every item either ships behind a provider or profile with tests, or is rejected in an ADR with measured reasons. Start each prompt by writing the ADR's "decision drivers"; abandon early if the drivers fail.

### P7.1 Argo Rollouts canary tied to Aegis gates
- **Owner / branch:** B · `agent/argo-rollouts` · **Needs:** P3.5, P4.6 · **Model:** Opus

```
Follow the standard preamble and finish.
1. `KubernetesProvider` option `strategy: canary` emits an Argo Rollout instead of a
   Deployment (steps 10% → 50% → 100%), traffic split via the gateway or a supported
   traffic router on k3d.
2. AnalysisTemplate queries Prometheus for the release's error rate and p95; the analysis
   result is recorded in the Flight Recorder; failed analysis → automatic abort, desired
   state rolls back to the previous approved release (audited).
3. Aegis remains the source of truth: Argo executes, Aegis decides and records.
Acceptance (k3d): good release promotes; injected-error release aborts and the previous
release keeps serving.
```

### P7.2 GitOps for the platform
- **Owner / branch:** B · `agent/gitops` · **Needs:** P3.3 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Argo CD (or Flux; ADR picks by memory footprint measured on k3d) manages the Aegis
   platform chart from this repo; model deployments stay Aegis-managed (document why:
   approvals and fencing live in Aegis, not git).
2. App-of-apps for core, obs profile, policies.
Acceptance: a chart change merged to main converges on k3d without manual helm.
```

### P7.3 Remote vLLM inference provider
- **Owner / branch:** integrator · `agent/vllm` · **Needs:** P6.1 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Register a remote OpenAI-compatible vLLM endpoint as an inference provider with
   health, model listing and token accounting; mTLS or bearer auth.
2. 🔒 Any paid GPU (RunPod, Azure NC, Modal) needs explicit user approval and a cost cap;
   otherwise test against a local llama.cpp server exposing the same API.
3. Benchmark Lab run comparing local small model vs remote vLLM (only if approved).
```

### P7.4 KServe provider evaluation
- **Owner / branch:** B · `agent/kserve` · **Needs:** P3.4 · **Model:** Opus

```
Follow the standard preamble and finish.
1. Measure KServe (raw deployment mode, no Knative) on k3d: memory, install complexity,
   arm64 support at the pinned version.
2. If it fits: `KServeProvider` emitting InferenceService with the Open Inference
   Protocol v2; contract tests pass. If not: ADR rejecting it with the measurements.
```

### P7.5 Temporal re-evaluation
- **Owner / branch:** A · `agent/temporal-adr` · **Needs:** P2.3 · **Model:** Opus

```
Follow the standard preamble and finish. Read docs/research/recommendations.md §3 and
docs/architecture/durable-ops.md.
Write an ADR comparing the measured ops table (P2.3 chaos results, throughput from a
small load test of claim/complete) with Temporal for Aegis's long human-in-the-loop
flows. Prototype one workflow (deploy with approval wait) on Temporal in a throwaway
branch only if the table shows a concrete gap. Decision with evidence; no migration
unless the gap is real.
```

### P7.6 Aegis Edge agent prototype
- **Owner / branch:** integrator · `agent/edge` · **Needs:** P3.1, P6.4 · **Model:** Opus

```
Follow the standard preamble and finish. Read docs/security/threat-model.md.
1. `aegis-edge` agent (small Python or Go binary): enrolls with a one-time token,
   gets a client certificate, opens an OUTBOUND mTLS connection only, pulls desired state
   for its scope (one org/environment), runs signed images via a local DockerProvider
   (or k3s), reports observed state. No inbound ports, no data leaves the site except
   status and metrics the scope allows.
2. Control plane: `edge_agents` table, scoped credentials, revocation, provider
   `EdgeProvider` that writes desired state for agents to pull.
3. ADR on the protocol (long-poll vs gRPC stream) and data boundary guarantees.
Acceptance: deploy to an edge agent in a second compose project; revoke → agent stops
receiving desired state; agent cannot read another scope (test).
```

### P7.7 Phase 7 review gate
- **Owner / branch:** F · `agent/review-phase-7` · **Needs:** chosen P7.x · **Model:** Opus
- Run the review gate prompt with N = 7, plus `security-reviewer` on Edge enrollment and mTLS.
