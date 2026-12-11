# Operator console (frontend/)

Vite + React 18 + TypeScript (strict), TanStack Query, Tailwind v4 with shadcn-style primitives in `src/components/ui.tsx`.
The typed client comes from the backend OpenAPI spec (`openapi-typescript` types + `openapi-fetch`).

## Run it locally
```sh
docker compose up -d --wait                       # Postgres on 55432 (repo root)
cd backend
uv run alembic upgrade head
uv run aegis bootstrap --org demo --email admin@demo --role admin       # prints an API key once
uv run aegis bootstrap --org demo --email member@demo --role member
uv run aegis bootstrap --org demo --email approver@demo --role approver
uv run uvicorn aegis.api.app:app --port 8000
cd ../frontend && pnpm install && pnpm dev        # http://localhost:5173, proxies /api -> :8000
```
Paste a key on the sign-in screen. It is kept in `sessionStorage` only (closing the tab signs you out).
Deployments start `bentoml serve` processes that outlive uvicorn; stop them with
`pkill -f "backend/.venv/bin/python.* -m bentoml serve"` when done.

## Screens
- Sign-in (API key) and `/me` in the header.
- Projects: list and create (the server enforces admin; a 403 is shown as returned).
- Project: model versions + Train (C, max_iter) + Evaluate; evaluations with metrics and per-gate pass/fail + Create release;
  releases with manifest digest, per-environment approval status, Approve and Deploy buttons; deployments with status,
  revision, endpoint and revision history; Predict panel (paste JSON rows, pick environment).
- Audit log: latest 500 events, outcome filter (client-side; the API has no filter parameter yet).

Every error shows HTTP status + the API `detail` verbatim. Every number on screen comes from the API; there is no demo data.

## Checks
```sh
pnpm typecheck && pnpm lint && pnpm build
pnpm test:e2e      # Playwright against the live API
```
`pnpm test:e2e` starts uvicorn (port `AEGIS_API_PORT`, default 8000) and Vite (5173) itself and stops both afterwards; both ports must be free.
It uses its own database `aegis_console_e2e` (created on first run, override with `AEGIS_E2E_DATABASE_URL`),
creates a fresh org with admin/member/approver keys per run, and kills the BentoML processes it started in global teardown.
Output (HTML report, traces, screenshots in `e2e-output/screens/`) goes to `frontend/e2e-output/` (gitignored).

## Regenerate the API types after a backend schema change
```sh
cd backend && uv run python -c "import json; from aegis.api.app import app; print(json.dumps(app.openapi(), indent=1))" > ../frontend/openapi.json
cd ../frontend && pnpm gen:api && pnpm typecheck
```
