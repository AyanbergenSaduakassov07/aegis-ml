# Prompt conventions

Every prompt in `phase-N.md` starts with "Follow the standard preamble and finish". Those are defined here once, so the prompts stay short.

## Standard preamble (paste-ready; prompts refer to it)

```
You are working on AEGIS ML, a self-hostable ML/LLM control plane (FastAPI API + worker +
independent inference services, Postgres authoritative). Before editing:
1. Read AGENTS.md (ownership, invariants, decisions) and `grep -n '^## ' PROJECT_STATUS.md`,
   then read only the sections this task touches.
2. Read the files this prompt names; find anything else by symbol, not by reading whole dirs.
3. Check library APIs with context7 before writing against a version you have not checked.
4. State in 3-5 lines: the engineering decision, the acceptance tests you will write, and
   what you will not build. Then build; do not stop for reversible decisions.
Rules: tests first for new logic; real Postgres/MLflow/BentoML in tests, mocks only at
external paid APIs; no f-string SQL, no print(), no bare except, no route→DB calls;
no billable resources, `terraform apply`, paid API keys or `git push` without the user's
explicit approval at that moment; never claim exactly-once; never invent a metric.
```

## Standard finish

```
Finish:
1. `cd backend && uv run --with ruff ruff check src tests && uv run pytest -m "slow or not slow"`
   (and `cd frontend && pnpm typecheck && pnpm lint && pnpm test:e2e` if frontend changed).
   Paste the real summary lines.
2. New migration? Round-trip it (`alembic downgrade -1 && alembic upgrade head`) and run
   `alembic check` (no drift).
3. Update PROJECT_STATUS.md: move this item to Done with one line + commit id; add any new
   known limitation. Update docs the prompt names. Add NOTICE entries for new dependencies
   (license + pinned version).
4. `git status && git diff --stat`; stage only your files; commit `<type>: <what>`.
5. Report: what works (with test output), what you did not verify, open risks.
```

## Review gate prompt (last prompt of every phase)

```
Follow the standard preamble. Review Phase N as a whole: `git log --oneline <phase-start>..HEAD`
and the diff. Run code-reviewer (Opus) and python-reviewer / typescript-reviewer in parallel
on the changed modules, plus security-reviewer if auth, artifacts, secrets or network
exposure changed. Also run `/codex:review` for an independent second opinion.
Verify each finding against the code before acting. Fix every HIGH/MEDIUM with a
regression test that fails on the old code; record LOW/deferred ones in PROJECT_STATUS
"Known limitations" with the reason. Write `docs/reviews/phase-N.md` (findings, verdicts,
fixes, commit ids). Follow the standard finish.
```

## Prompt fields

- **Owner / branch:** workstream and `agent/<task>` branch (see AGENTS.md ownership).
- **Needs:** prompts that must be merged first.
- **Model:** who should run it (Opus for design-heavy, Sonnet for bounded implementation, Codex for parallel bounded specs).
- 🔒 marks a user gate: the prompt stops and asks before the gated action.
