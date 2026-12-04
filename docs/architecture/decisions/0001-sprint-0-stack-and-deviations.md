# ADR 0001 — Sprint 0 stack choices and deviations from the blueprint

- **Status:** Proposed (awaiting owner review)
- **Date:** 2026-12-03
- **Blueprint reference:** Part H section 21, Part K Sprint 0

## Decision

Follow the blueprint stack (React + TypeScript + Vite, Tailwind, TanStack Query, FastAPI,
Pydantic, SQLAlchemy + Alembic, PostgreSQL, Redis, Docker Compose, Pytest, Vitest) as a
modular monolith, with the repository layout from section 21.2.

## Choices the blueprint left open, or where we deviated

| Topic | Choice | Why |
|---|---|---|
| Existing code | New repository. The public `solar-design-suite` prototype (single HTML file) is left untouched and not ported. | Its cable/derating tables have no recorded source and show internal inconsistencies (see `docs/legacy/solar-design-suite-review.md`). Porting them would break rule 6. |
| Python packaging | One `pyproject.toml` at the root, managed by **uv**, building `azra_api` plus the three `services/*` packages. | One lockfile, one virtualenv, one type-check run. The services remain separate packages so they can be extracted later. |
| Python version | Code targets 3.12+; Docker image uses 3.13. | Both are current, supported releases. |
| Test HTTP client | `httpx2` | The current Starlette `TestClient` deprecates `httpx` in favour of `httpx2`; warnings are treated as errors. |
| ESLint | v9 (not v10) | `eslint-plugin-jsx-a11y` does not yet support ESLint 10, and accessibility linting matters more (rule 19). |
| PostgreSQL / Redis images | `postgres:17-alpine`, `redis:7-alpine` | Stable and widely hosted. Redis 7's licence is unchanged from what managed providers offer; revisit (Valkey/Redis 8) when choosing production hosting. |
| Web serving in Docker | Static build behind nginx, which also proxies `/api` | Same-origin requests: no CORS needed in the browser, closer to production. |
| uv in the API image | Installed with `pip` instead of copying from `ghcr.io/astral-sh/uv` | Avoids a second registry. Either works. |
| Background jobs | **Not chosen yet** (RQ vs Celery) | First needed in Sprint 7 (document generation). Redis is provisioned now. |
| PDF route | **Not chosen yet** (Playwright vs ReportLab) | Sprint 7 decision. |
| Authentication | **Not chosen yet** (server-side sessions vs OIDC provider) | Sprint 1 decision; needs owner input on hosting, SSO needs and budget. |
| Payments | **Not chosen yet** | Sprint 9; India gateway and US provider depend on merchant eligibility. |

## Consequences

- `make check` and CI run the same lint, format, type and test commands.
- Sprint 1 must decide the authentication approach before the identity work begins.
