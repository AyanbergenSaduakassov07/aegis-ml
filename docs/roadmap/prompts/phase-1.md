# Phase 1 — close the vertical slice

### P1.1 Console merged and verified
- **Owner / branch:** E · `agent/console` · **Needs:** — · **Model:** Sonnet
- Status: built in workstream E (f671864) and merged with this roadmap. Remaining follow-ups are below as a prompt.

```
Follow the standard preamble and finish. Read docs/runbooks/frontend.md and
frontend/e2e/console.spec.ts.
Close the console's Phase 1 gaps:
1. Backend: `projects.create_project` denies members with require_role, so the 403 is not
   audited (breaks invariant 4). Route it through services.common.deny(). Test: a member's
   project-create attempt writes an audit event with outcome "denied".
2. Backend: add an optional `outcome` query parameter to GET /audit-events
   (enum success|denied|failed|superseded); console uses it and drops its client-side
   `shortcut:` filter.
3. Backend + console: DELETE /deployments/{id} (admin only, audited) that stops the serving
   process via provider.delete and marks the deployment "deleted". Playwright teardown
   uses it instead of pkill.
4. Regenerate openapi.json + src/api/schema.d.ts; add a CI-ready check
   (`pnpm gen:api && git diff --exit-code`) to the runbook.
5. Add an axe-core accessibility check to the Playwright suite for every page; fix
   violations. Test at 390px width.
Acceptance: new pytest cases for 1-3; Playwright green including axe; no pkill in teardown.
```

### P1.2 Manifest v2 (in-toto shape) and MLflow alias projection
- **Owner / branch:** integrator · `agent/manifest-v2` · **Needs:** P1.1 · **Model:** Opus

```
Follow the standard preamble and finish. Read backend/src/aegis/services/releases.py,
backend/src/aegis/integrity.py, docs/research/recommendations.md §1 steps 5 and 7.
1. Introduce `aegis.release/v2`: an in-toto Statement v1 (`_type`, `subject[{name, digest}]`
   with the model artifact digest, `predicateType: https://aegis.dev/release/v2`,
   `predicate` = the current manifest body). Keep v1 releases verifiable (dispatch on schema).
   Add `serving.image: null` now so Phase 3 only fills it.
2. After a production approval, project it into MLflow:
   `set_registered_model_alias(name, "aegis-production", version)`. MLflow is a projection:
   Aegis never reads the alias back. Failure to project is audited and does not fail the
   approval.
3. ADR 0002: manifest versioning and why approvals bind the digest of the whole statement.
Acceptance: v1 and v2 releases both deploy; changing any v2 field changes the digest
(Hypothesis); alias set after approval (real MLflow); alias failure audited.
```

### P1.3 Phase 1 review gate
- **Owner / branch:** F · `agent/review-phase-1` · **Needs:** P1.1, P1.2 · **Model:** Opus
- Run the review gate prompt from `README.md` with N = 1 (start: first commit).
