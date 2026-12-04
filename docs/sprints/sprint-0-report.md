# Sprint 0 report — Repository and engineering governance

- **Date:** 2026-12-03
- **Blueprint sections:** Part K Sprint 0; Part M section 31 (“First task — Sprint 0 only”); Part H 21–21.2
- **Status:** Complete, awaiting owner review. Sprint 1 not started.

## 1. Repository inspection

- The build package contained only the blueprint and the first-message prompt. No application code.
- The one existing GitHub repository, `zarenewables-tech/solar-design-suite` (public), is a single
  `index.html` React prototype with no backend or tests. It was **not modified**. Its cable tables
  and factors are unsourced and internally inconsistent, so nothing was ported. Details:
  `docs/legacy/solar-design-suite-review.md`.
- Detected stack of the prototype: React 18 via CDN + in-browser Babel, plain JavaScript.
- New repository created with the blueprint stack (ADR `docs/architecture/decisions/0001-…`).

## 2. What is implemented

- Monorepo layout per blueprint 21.2 (`apps/`, `services/`, `packages/`, `templates/india|us`,
  `migrations/`, `tests/`, `infra/`, `docs/`).
- `CLAUDE.md` with all 20 non-negotiable rules plus engineering-safety rules.
- FastAPI app: typed settings (refuses weak secrets / wildcard CORS in staging and production),
  JSON logging with request IDs, security headers, CORS allow-list,
  `GET /api/v1/health` (liveness) and `GET /api/v1/health/ready` (PostgreSQL + Redis, 503 on failure).
- Alembic configured (no tables yet; first migration is Sprint 1).
- React + TypeScript + Vite + Tailwind web app with a working **System status** page (loading,
  success, dependency-down and API-unreachable states, a working “Check again” button) and an
  engineering-responsibility notice.
- Docker Compose: postgres, redis, api, web, each with a health check; ports bound to 127.0.0.1.
- Tooling: ruff (lint + format), mypy strict, pytest; ESLint (incl. jsx-a11y), Prettier, tsc strict, Vitest.
- GitHub Actions CI: API job (lint, format, types, tests + coverage, migrations, integration tests
  against service containers), web job (lint, format, types, tests, build), Docker job (compose up
  `--wait`, curl all health endpoints).
- `Makefile`, `.env.example`, `.gitignore`, `.dockerignore`, `.editorconfig`, PR template.
- Backlog for Sprints 1–11 and Release 1 acceptance tests: `docs/sprint-backlog.md`.

## 3. Tests and checks actually run (2026-12-03)

| Command | Result |
|---|---|
| `uv run ruff check .` | All checks passed |
| `uv run ruff format --check .` | 48 files already formatted |
| `uv run mypy` (strict) | Success: no issues found in 16 source files |
| `uv run pytest` | 26 passed, 1 deselected (integration) |
| `uv run pytest --cov=azra_api` | 90% line coverage of `azra_api` |
| `uv run pytest -m integration` (against compose Postgres + Redis) | 1 passed |
| `uv run alembic upgrade head && uv run alembic check` | No new upgrade operations detected |
| `npm run lint` / `format:check` / `typecheck` | Clean |
| `npm test` (Vitest) | 2 files, 6 tests passed |
| `npm run build` | Built (JS 258 kB, 81 kB gzip) |
| `docker compose up` | postgres, redis, api, web all `healthy` |
| `curl :8000/api/v1/health` | 200 |
| `curl :8000/api/v1/health/ready` | 200, postgres ok, redis ok |
| `curl :8080/healthz` and `:8080/api/v1/health/ready` (via nginx) | 200, 200 |
| Stop redis, `curl :8000/api/v1/health/ready` | 503, redis `ConnectionError`; 200 again after restart |

**Caveat on the Docker run:** the build sandbox intercepts TLS, so images were built from a copy of
the two Dockerfiles that only adds the sandbox's CA certificate, then started with the real
`docker-compose.yml`. The committed Dockerfiles were not changed for this. The CI Docker job is
the first unmodified build; it has not run yet because there is no GitHub repository.

## 4. Known gaps and risks

- CI has not run on GitHub yet (no repository).
- No browser screenshot or Playwright test of the web page yet (Playwright arrives with Sprint 1 UI).
- Authentication approach (sessions vs OIDC provider), job queue (RQ vs Celery), PDF route and
  payment providers are deliberately undecided (ADR 0001).
- Production hosting, data residency (India vs US data) and backups are Sprint 10 decisions.
- Redis 7 chosen for local use; revisit licence/provider when picking production hosting.

## 5. Items Azra must verify or supply

1. Approve the repository location and visibility (private recommended).
2. Confirm the legacy prototype findings and decide whether to make `solar-design-suite` private or
   label it “unverified prototype”.
3. Before Sprint 1: choose authentication approach (or let us recommend one) and whether MFA is
   mandatory for owners/admins.
4. Before Sprint 4–5 (blueprint 26, 32): reviewed module/inverter datasheets, verified cable tables
   with installation methods, 5 reference projects with checked calculations, sample SLDs.
5. Before Sprint 6: pilot DISCOM/state (Delhi NCR profiles) and pilot US AHJ/utility checklists,
   with adopted code editions and evidence.
6. Trademark check for the “Azra SolarOps” name before public launch (blueprint header).

## 6. Checklist

| Sprint 0 item | Status |
|---|---|
| Inspect repository, preserve code | Complete |
| CLAUDE.md, README, architecture notes, .env.example | Complete |
| Repository layout | Complete |
| Docker Compose (web, API, PostgreSQL, Redis) | Complete |
| Lint, format, type checks, tests | Complete |
| CI workflow | Complete (not yet run on GitHub) |
| Task checklist from specification | Complete |

## 7. Recommended next sprint

Sprint 1 — identity, tenancy and permissions. Not started; waiting for owner review.
