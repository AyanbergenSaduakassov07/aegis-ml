# Phase 6 — LLMOps, identity, hardening, industrial workloads

Exit: the gateway serves an LLM/RAG app with streaming, token accounting, budgets and fallbacks; OIDC login; model servers sandboxed and signature-verified; C-MAPSS and sanitized Volve run through the full lifecycle.

### P6.1 LLM gateway
- **Owner / branch:** integrator · `agent/llm-gateway` · **Needs:** P2.5 · **Model:** Opus

```
Follow the standard preamble and finish. Read services/gateway.py and ADR 0001 (no
LiteLLM import in processes holding secrets).
1. `InferenceProvider` adapters over httpx: OpenAI-compatible (covers vLLM, Ollama,
   llama.cpp server, Azure OpenAI) and Anthropic Messages. Provider keys come from env /
   Key Vault, never from request bodies, never logged.
2. POST /v1/projects/{p}/chat with SSE streaming passthrough; token usage from provider
   responses (streaming usage events), stored per request.
3. Circuit breaker per upstream (closed/open/half-open), timeouts, bounded retries for
   idempotent failures only; policy-aware fallback: a project policy lists allowed
   providers/models and data-residency tags; fallback never crosses a disallowed boundary.
4. Local default: a small model via Ollama or llama.cpp (Qwen/Llama ~1-3B, arm64) so no
   paid key is needed; paid providers 🔒 only with the user's own key.
Acceptance: streaming test against the local server; breaker opens after N failures and
half-opens; fallback to an allowed provider only (test with a disallowed one).
```

### P6.2 RAG workload and LLM evaluation gates
- **Owner / branch:** D · `agent/rag` · **Needs:** P6.1, P4.6 · **Model:** Opus

```
Follow the standard preamble and finish.
1. workloads/rag: small public corpus (e.g. Aegis docs themselves or a public standards
   text), pgvector in the existing Postgres, embeddings via a small local model; the
   release manifest binds corpus digest, chunking config, prompt template digest, model.
2. Eval set (≥50 Q/A with sources, written and reviewed, stored in repo); metrics:
   retrieval hit@k, answer faithfulness with citations checked deterministically
   (cited chunk contains the claim's key span) plus an optional LLM judge clearly labelled.
3. Prompt-injection suite (OWASP LLM01): injected instructions in corpus documents and
   user input; gate fails if the app leaks system prompt or follows corpus instructions.
Acceptance: degraded prompt template is rejected by the gate; injection suite runs in CI
with the local model.
```

### P6.3 OIDC and roles
- **Owner / branch:** integrator · `agent/oidc` · **Needs:** P1.1 · **Model:** Opus

```
Follow the standard preamble and finish. Read backend/src/aegis/auth.py.
1. OIDC authorization-code + PKCE for the console (Keycloak in compose for dev; Entra ID
   config for Azure); backend validates JWTs (issuer, audience, exp, JWKS cache with
   rotation). API keys stay for machine clients, hashed as today.
2. Claims → org + role mapping table; no auto-provisioning of admin.
3. Console login flow; tokens in memory only, refresh via the provider.
Acceptance: expired/foreign-issuer/wrong-audience tokens rejected; cross-tenant tests run
with OIDC principals too.
```

### P6.4 Security hardening
- **Owner / branch:** integrator + B · `agent/hardening` · **Needs:** P3.6 · **Model:** Opus

```
Follow the standard preamble and finish. Read docs/security/threat-model.md.
1. cosign keyless/key-pair signing of model images in CI; deploy verifies the signature
   and the SBOM attestation for the exact digest; unsigned → refused + audited.
2. Secrets: Key Vault (Azure) / k8s Secrets via external-secrets; nothing secret in env
   files committed; settings validate required secrets at startup.
3. bandit + pip-audit + pnpm audit in CI; CSP and security headers on the console; API
   rate limits on auth endpoints.
4. Threat model v2 (STRIDE per trust boundary, incl. LLM gateway and Edge) with each
   mitigation linked to a test.
Acceptance: unsigned image refused (test); security-reviewer pass with no HIGH open.
```

### P6.5 Cost accounting and budgets
- **Owner / branch:** integrator · `agent/cost` · **Needs:** P6.1, P4.2 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. Per project: compute seconds per deployment (from observed lifecycle events) × a
   configured price table; LLM tokens × provider price table (versioned, dated, source
   URL recorded). Everything labelled "estimated" unless reconciled with a bill
   (Azure Cost Management export in P5.4).
2. Monthly budgets with soft (alert) and hard (gateway 402) limits.
3. Console cost page from the API only.
Acceptance: hard budget blocks requests; price-table change is versioned and audited.
```

### P6.6 NASA C-MAPSS workload
- **Owner / branch:** D · `agent/cmapss` · **Needs:** — (lifecycle exists) · **Model:** Sonnet

```
Follow the standard preamble and finish. Use the `petroleum-engineering` skill only if
relevant; this is turbofan RUL.
1. workloads/cmapss: download FD001 from the official NASA source with checksum pinned;
   preprocessing (piecewise-linear RUL cap, per-engine split — never split rows of one
   engine across train/test).
2. Model: gradient boosting on windowed features (sklearn/LightGBM, skops-safe types);
   metrics: RMSE and the NASA asymmetric score on the official test set.
3. Generalize lifecycle: task type (classification | regression) and dataset adapters so
   gates use the right metric; release manifest records dataset source + digest.
4. Serving signature for windowed input; console predict panel accepts it.
Acceptance: full lifecycle e2e on C-MAPSS; a deliberately leaky split is caught by a test.
Record real metrics with the hardware descriptor; compare only to cited published baselines.
```

### P6.7 Sanitized Volve hybrid forecaster
- **Owner / branch:** D · `agent/volve` · **Needs:** P6.6 · **Model:** Opus

```
Follow the standard preamble and finish. Use the `petroleum-engineering` skill.
Source: https://github.com/AyanbergenSaduakassov07/volve-hybrid-forecast (the user's
repo). Volve is Equinor's public dataset — keep its license terms in NOTICE; use no
confidential data.
1. Port the hybrid (Arps decline + ML residual) forecaster as a workload; time-based
   splits only; P10/P50/P90 outputs.
2. Gates: backtest error on held-out months, monotonic cumulative production, P10 ≤ P50 ≤
   P90.
3. Serving returns a forecast horizon; console shows it as a chart from the API.
Acceptance: full lifecycle e2e; a forecast violating P-ordering fails the gate.
```

### P6.8 Phase 6 review gate
- **Owner / branch:** F · `agent/review-phase-6` · **Needs:** P6.1–P6.7 · **Model:** Opus
- Run the review gate prompt with N = 6, plus `llm-top-10` and `agent-security` skills on the gateway and RAG app.
