# Azra SolarOps

Multi-tenant Solar PV and BESS engineering workflow platform for EPCs in **India** and the
**United States**, by Azra Renewable Private Limited.

> **Status: Sprint 0 (repository and engineering governance).** The repository, tooling, Docker
> stack, health checks and CI are in place. No product features exist yet: no users, projects,
> calculations or documents. See [`docs/sprint-backlog.md`](docs/sprint-backlog.md).

The platform assists design production. It is not the engineer of record, it does not approve
designs, permits or interconnections, and a calculation PASS is never an authority approval.
Read [`CLAUDE.md`](CLAUDE.md) for the non-negotiable engineering and security rules.

## Stack

| Layer | Choice |
|---|---|
| Web | React 19 + TypeScript + Vite + Tailwind CSS + TanStack Query |
| API | Python 3.12+ FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| Data | PostgreSQL 17, Redis 7 |
| Tooling | uv, ruff, mypy (strict), pytest · npm, ESLint, Prettier, Vitest |
| Local runtime | Docker Compose |
| CI | GitHub Actions |

Architecture notes: [`docs/architecture/overview.md`](docs/architecture/overview.md).

## Quick start with Docker (recommended)

Prerequisites: Docker Desktop (or Docker Engine) with Compose v2, and Git.

```bash
git clone <your-repo-url> azra-solarops
cd azra-solarops
cp .env.example .env          # local defaults work as-is
docker compose up --build -d
docker compose ps             # all four services should show "healthy"
```

Then open:

| What | URL |
|---|---|
| Web app (system status page) | http://localhost:8080 |
| Web container health | http://localhost:8080/healthz |
| API liveness | http://localhost:8000/api/v1/health |
| API readiness (PostgreSQL + Redis) | http://localhost:8000/api/v1/health/ready |
| API docs (OpenAPI) | http://localhost:8000/api/docs |

Stop with `docker compose down` (add `-v` to also delete the local database volume).

If ports 5432, 6379, 8000 or 8080 are already used on your machine, change `POSTGRES_PORT`,
`REDIS_PORT`, `API_PORT` or `WEB_PORT` in `.env`.

## Local development without Docker for the apps

Prerequisites: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+, and PostgreSQL + Redis
(easiest: `docker compose up -d postgres redis`).

```bash
cp .env.example .env
make setup                     # uv sync + npm ci in apps/web
make api                       # API on http://localhost:8000 with auto-reload
make web                       # Vite dev server on http://localhost:5173 (proxies /api to :8000)
```

Without `make` (e.g. plain Windows PowerShell):

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn azra_api.main:app --reload --app-dir apps/api
cd apps/web && npm ci && npm run dev
```

## Quality checks

```bash
make check              # what CI runs
make test-integration   # readiness against real PostgreSQL + Redis
```

Individually:

```bash
uv run ruff check .            # lint
uv run ruff format --check .   # formatting
uv run mypy                    # strict type checks
uv run pytest                  # unit tests (integration tests excluded by default)
uv run pytest -m integration   # integration tests

cd apps/web
npm run lint && npm run format:check && npm run typecheck && npm test && npm run build
```

## Health checks

- `GET /api/v1/health` — liveness. The API process is running. No dependency calls.
- `GET /api/v1/health/ready` — readiness. Returns `200` when PostgreSQL and Redis answer,
  `503` with per-dependency status otherwise. Error details are limited to the exception class so
  hostnames and credentials never leak.
- `GET /healthz` on the web container — nginx is serving.

Every response carries an `X-Request-ID` header for log correlation.

## Repository layout

```
apps/api/            FastAPI application (package azra_api)
apps/web/            React web application
services/            calculation_engine, rules_engine, document_engine (domain packages)
packages/            shared-types, ui (TypeScript, added when needed)
templates/india/     India document templates (country-separated)
templates/us/        US document templates (country-separated)
migrations/          Alembic migrations
tests/               unit, integration, e2e, engineering_golden_cases
infra/               Dockerfiles, nginx config, deployment notes
docs/                architecture, ADRs, API, engineering methods, country packs, backlog
```

## Configuration

All settings come from environment variables, documented in [`.env.example`](.env.example).
In `staging`/`production` the API refuses to start with the placeholder `SECRET_KEY`, a key
shorter than 32 characters, or `CORS_ORIGINS=*`.

## License

Proprietary. © Azra Renewable Private Limited. All rights reserved.
