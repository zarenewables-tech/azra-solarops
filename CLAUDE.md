# CLAUDE.md — Azra SolarOps

Instructions for Claude (and any AI coding assistant) working in this repository.
The product source of truth is `AZRA_SOLAROPS_PRODUCT_BLUEPRINT.md` (v1.0, 03 Dec 2026),
kept outside this repo in the Azra build package. Read it in full before coding.
`docs/sprint-backlog.md` tracks progress against its roadmap (Part K).

## What this product is

A multi-tenant B2B Solar PV and BESS engineering workflow platform for India and the
United States, built by Azra Renewable Private Limited. It assists engineers; it is never
the engineer of record, and it never approves a design, permit or interconnection by itself.

## Non-negotiable rules (blueprint Part M, section 31)

1. Read the entire blueprint before coding. Summarise the architecture and create a task checklist.
2. Inspect the existing repository before changing anything. Preserve existing working code and explain any proposed destructive change.
3. Do not attempt to build the whole system in one response or one giant code dump. Implement the roadmap sprint by sprint.
4. Do not ask the owner to configure individual code nodes manually. Provide complete files, commands, migrations, tests and Docker configuration wherever possible.
5. Prefer a modular monolith and the technology stack in the blueprint unless the repository has a strong existing reason to differ. Explain any deviation.
6. Do not invent electrical standards, clause numbers, AHJ requirements, DISCOM requirements, cable ampacity tables, equipment ratings or certification status.
7. All engineering calculations must be deterministic Python functions/services with typed inputs, explicit units, unit tests, calculation version and reproducible input/output snapshots. Never use an LLM to calculate electrical design values.
8. Every country/jurisdiction rule must have an exact source, edition, effective date, reviewer, status and tests before it can be marked active.
9. If required inputs or verified rule tables are missing, return a visible warning or “engineer review required”; never silently assume a value or produce a false PASS.
10. AI may extract candidate data from files or explain stored results, but a human must confirm critical engineering data. Keep the source document/page or evidence reference for extracted values.
11. Never claim a project is compliant, permit-ready or approved solely because software checks pass. Final issue requires authorised engineer review and any required professional/authority approval.
12. Keep previous calculation runs, issued documents and design revisions immutable. Changes create a new revision.
13. Every API endpoint must enforce organisation membership, role permissions and tenant isolation. Never rely only on front-end hiding.
14. Add automated tests with each feature. Do not move to the next sprint with failing tests or unresolved security/engineering defects.
15. Use synthetic fixtures only for software tests, clearly label them as non-design examples, and never present them as actual engineering guidance.
16. Do not hard-code plan prices, country limits, code editions or tax rules. Store them as configurable data with effective dates.
17. Keep India and US workflows separate where compliance differs. A project can use exactly one selected country pack at a time.
18. Keep secrets out of source control. Provide `.env.example`, not real credentials.
19. Produce an accessible responsive UI with real loading, empty, success, warning and error states. Do not create decorative buttons that do nothing.
20. Make the product usable by engineers who need traceability: show inputs, units, sources, assumptions, rule pack, calculation version and review status.

## Engineering-safety rules that apply to every change

- Result statuses are exactly `PASS`, `FAIL`, `WARNING`, `NOT CHECKED`, `NOT APPLICABLE` (blueprint 9.2).
  A PASS is a calculation check, not an approval.
- Missing jurisdiction profile → label output **“Engineering worksheet — jurisdiction compliance not verified”**; never show a green “compliant” badge (blueprint 3, 23).
- Missing verified cable table → **“ampacity data unavailable — engineer selection required”** (blueprint 12).
- “Published edition” ≠ “adopted edition”. Never infer an AHJ's NEC/NFPA 855 edition, or a DISCOM's process, from the latest publication.
- PM-Surya Ghar scheme rules apply only to projects flagged for that scheme, never to C&I by default.
- Never fabricate PE/engineer names, seals, signatures or clause citations.
- Synthetic test values must live in test fixtures with a comment `# SYNTHETIC TEST FIXTURE — not design data`.
- `tests/engineering_golden_cases/` only accepts cases supplied and signed off by Azra engineering reviewers (each case folder needs `REVIEW_SIGNOFF.md`; a test enforces this).
- Calculation code lives in `services/calculation_engine`; the UI never holds an authoritative formula.
- Internal units are SI; store value + unit; convert only at API/UI boundaries.

## Repository map

```
apps/api/azra_api/     FastAPI app (modular monolith entry point)
apps/web/              React + TypeScript + Vite + Tailwind
services/calculation_engine/  deterministic engineering functions (Sprint 4+)
services/rules_engine/        country/jurisdiction rule packs (Sprint 6+)
services/document_engine/     PDF/DXF generation (Sprint 7+)
packages/              shared TS types / UI components (when needed)
templates/india, templates/us  country-separated document templates
migrations/            Alembic migrations (PostgreSQL)
tests/                 cross-cutting unit, integration, e2e, engineering golden cases
infra/                 Dockerfiles, nginx, deployment notes
docs/                  architecture, ADRs, API, engineering methods, country packs
```

## Commands

```bash
make setup          # uv sync + npm ci
make check          # everything CI runs: lint, format check, types, tests, web build
make up             # docker compose up --build (web :8080, api :8000)
make test-integration   # needs postgres + redis running
```

Python: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
Web (in `apps/web`): `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm test`, `npm run build`.

## Working method per sprint (blueprint Part M)

Start: state the objective, blueprint sections, files/tables likely to change, assumptions and blockers.
During: smallest end-to-end slice; migration; backend validation + permission checks; UI; tests for
success, failure, missing data, permissions and edge cases; update API docs and README.
End: report what is implemented, files changed, migrations, commands, test commands **with actual
results**, working screens/endpoints, gaps/risks, items needing Azra engineer verification, a
complete/partial/not-started checklist, and the recommended next sprint. **Then stop for owner review.**

## Conventions

- Python 3.12+, `ruff` (lint + format), `mypy --strict`, `pytest`. Line length 100.
- TypeScript strict, ESLint (typescript-eslint), Prettier, Vitest + Testing Library.
- Every customer-owned table: UUID PK, `organization_id`, `created_by`, `created_at`, `updated_at` (UTC).
- Never log secrets, tokens, passwords, payment data or unnecessary personal data.
- Commit messages: imperative mood, reference the sprint (e.g. `sprint-1: add memberships table`).
