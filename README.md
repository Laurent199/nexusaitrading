# NEXUS Trading Signals

AI-powered market intelligence and automated trading infrastructure.

Monorepo containing the web application, backend API, market-data engine,
AI engine, risk engine, execution gateway and performance engine.

## Layout

- `apps/web` — Next.js institutional terminal (TypeScript, Tailwind)
- `apps/api` — FastAPI backend (`/api/v1`)
- `services/` — market-data, ai-engine, risk-engine, execution, performance
- `integrations/` — MT5/MT4 Expert Advisors and Python bridges
- `infrastructure/` — docker, nginx, monitoring, deployment
- `shared/` — contracts, schemas, constants
- `docs/` — architecture, API, database, trading safety
- `apps/api/migrations/` — PostgreSQL migrations (Supabase-compatible)

## Stack

- Frontend: Next.js + TypeScript + Tailwind CSS
- Backend: Python + FastAPI
- Database: Supabase (PostgreSQL) — see `apps/api/migrations/`
- Cache / realtime: Redis (optional, via `docker-compose.yml`)
- Market data: MT5 bridge first; independent provider adapters later
- Execution: MT5/MT4 Expert Advisors behind the execution gateway

## Getting started

**One command (Windows, all services):**

```powershell
npm run start:all   # launches API, web, MT5 bridge, collectors,
                    # predictor, evaluator, executor, reconciliation
npm run stop:all    # stops everything started by start:all
```

Logs land in `logs/<service>.log`. Requires the MT5 terminal logged in
for the bridge; set `EXECUTOR_ENABLED=false` in `apps/api/.env` to run
everything except automated order dispatch.

**Manual (per service):**

```bash
# Frontend
cd apps/web && npm install && npm run dev

# Backend
cd apps/api && python -m venv .venv && .venv/Scripts/activate
pip install -e ".[dev]" && uvicorn app.main:app --reload

# Optional local Postgres/Redis (Supabase is the primary DB)
docker compose up -d
```

Copy `.env.example` to `.env` and fill in values. Never commit secrets.
