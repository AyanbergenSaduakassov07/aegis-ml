# Phase 8 — v1.0

Exit: every acceptance scenario has a test against real infrastructure and recorded evidence; independent review findings are closed; v1.0 is tagged.

### P8.1 Acceptance matrix with evidence
- **Owner / branch:** F · `agent/acceptance` · **Needs:** Phases 2–6 · **Model:** Opus

```
Follow the standard preamble and finish. Read docs/roadmap/ROADMAP.md "Acceptance
scenarios".
For each scenario run its tests on the stated infrastructure (native, compose, k3d,
Azure if still provisioned and approved) and store evidence in
docs/acceptance/<scenario>.md: command, commit id, date, environment descriptor, raw
output excerpt, trace/dashboard links or screenshots. Any scenario without passing
evidence is listed as NOT PROVEN with the reason — never marked done on intent.
Add `make acceptance` that runs everything runnable locally in sequence, one profile at a
time (16 GB constraint).
```

### P8.2 Independent review
- **Owner / branch:** F · `agent/review-v1` · **Needs:** P8.1 · **Model:** Opus + Codex

```
Follow the standard preamble and finish.
In parallel: `/codex:review` on the whole repo; security-reviewer on auth, tenancy,
artifacts, gateway, Edge, infra; ponytail-audit for dead code and over-building;
database-reviewer on migrations and hot queries (EXPLAIN on the claim query and the
audit/hash-chain insert under load).
Verify each finding; fix HIGH/MEDIUM with regression tests; delete dead code; write
docs/reviews/v1.md.
```

### P8.3 Release v1.0
- **Owner / branch:** integrator · `agent/release-v1` · **Needs:** P8.2 · **Model:** Sonnet

```
Follow the standard preamble and finish.
1. README: what Aegis is, architecture diagram (Mermaid), quickstart per profile with
   measured memory, the acceptance table linking evidence, honest limitations.
2. Docs audit: every runbook executed once from a clean clone; fix drift.
3. NOTICE complete (every dependency + upstream design borrowings, pinned versions);
   🔒 ask the user to choose a LICENSE (MIT / Apache-2.0 / other) and add it.
4. Demo script (docs/demo.md, ~5 min): degraded model rejected → approval → deploy →
   tampered artifact refused → worker killed mid-deploy recovers → rollback → trace and
   incident replay. Every step uses real infrastructure.
5. CHANGELOG, tag v1.0.0 (🔒 push only with approval), GitHub release notes.
Done = the project's end: all acceptance scenarios proven or explicitly scoped out in an
ADR, v1.0 tagged.
```
