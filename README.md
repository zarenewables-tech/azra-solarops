# Azra SolarOps

Multi-tenant Solar PV and BESS engineering workflow platform for EPCs in **India** and the
**United States**, by Azra Renewable Private Limited.

> **Status: Sprint 10 in progress (software complete; the pilot deployment waits for Azra's hosting account).** Identity and teams, clients and project
> intake, the equipment library, design revisions, PV string and cable calculations, the standards
> source register, versioned rule packs, jurisdiction profiles and draft document packages
> (template single-line diagram, schedules, BOQ, calculation reports, DXF export) and internal QA
> review with checker and approving-engineer sign-off, the client review portal, issuing approved
> packages and comparing package versions, plans with a project-credit ledger, quotes with client approval, invoices with online payment (off until provider keys are set), and the main dashboard, team workload and analytics work. No rule values are shipped. See
> [`docs/sprint-backlog.md`](docs/sprint-backlog.md).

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
docker compose ps             # all services should show "healthy"
```

Then open:

| What | URL |
|---|---|
| Web app (sign up / sign in) | http://localhost:8080 |
| Local email inbox (Mailpit): invitations, password resets | http://localhost:8025 |
| Web container health | http://localhost:8080/healthz |
| API liveness | http://localhost:8000/api/v1/health |
| API readiness (PostgreSQL + Redis) | http://localhost:8000/api/v1/health/ready |
| API docs (OpenAPI) | http://localhost:8000/api/docs |

Stop with `docker compose down` (add `-v` to also delete the local database volume).

To try it: open http://localhost:8080, choose **Create a company account**, then invite a
colleague from **Team**. The invitation email appears in Mailpit at http://localhost:8025.

If ports 5432, 6379, 8000, 8080, 8025 or 1025 are already used on your machine, change `POSTGRES_PORT`,
`REDIS_PORT`, `API_PORT` or `WEB_PORT` in `.env`.

## Local development without Docker for the apps

Prerequisites: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+, and PostgreSQL + Redis
(easiest: `make deps`, which starts PostgreSQL, Redis and Mailpit in Docker).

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
make deps               # API tests use a real PostgreSQL (database azra_test) and Redis (db 15)
make check              # what CI runs
make test-integration   # readiness against real PostgreSQL + Redis
```

Individually:

```bash
uv run ruff check .            # lint
uv run ruff format --check .   # formatting
uv run mypy                    # strict type checks
uv run pytest                  # unit + API tests (needs `make deps`)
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

## Sign-in and security (Sprint 1)

- Server-side sessions in HttpOnly cookies, CSRF tokens on every signed-in write, Argon2id
  password hashing, rate limits on sign-in, sign-up, password reset and invitations.
- 11 organisation roles from the blueprint. The API checks permissions on every request, and
  people outside an organisation get "not found" for anything inside it.
- Every membership, invitation, settings and sign-in event is written to an append-only audit log.

Details: [ADR 0002](docs/architecture/decisions/0002-authentication-sessions-and-rbac.md) and
[`docs/api/README.md`](docs/api/README.md).

## Clients, projects and intake (Sprint 2)

- **Clients** with contacts (one primary contact per client).
- **Projects** with a six-step wizard (basic data, location and authority, electrical system,
  equipment, deliverables, uploads). Every step can be saved as a draft and resumed.
- Each project uses exactly one country pack (India or US), fixed at creation. India and US
  authority fields are separate.
- No verified jurisdiction profiles exist yet, so every project shows **“Engineering worksheet —
  jurisdiction compliance not verified”**. An engineering reviewer must acknowledge this before the
  project can move to Ready for Engineering. There is no “compliant” badge anywhere.
- An **intake checklist** shows required and recommended items; engineering statuses are blocked
  until required items are present. “Approved for issue” and “Delivered” are blocked until the
  engineer sign-off workflow exists (Sprint 8).
- **File uploads** are type-checked, hashed (SHA-256), versioned and downloadable only by members
  with permission. Locally they are stored in the `api-files` Docker volume.

## Equipment library and design revisions (Sprint 3)

- **Equipment library** (`/equipment`): manufacturers and models with ratings copied from the
  datasheet, datasheet upload, certifications with certificate files, and engineer verification.
  New or changed entries are always unverified until an engineer checks them against the datasheet.
- **Design revisions** (`/projects/{id}/design`): R0, R1 … each with a reason. Equipment added to a
  revision is a frozen copy, so later library edits never change it. Creating a new revision locks
  the previous one, and the database refuses any change to a locked revision.
- Warnings ("engineer review required") list missing equipment, missing ratings, unverified
  equipment and missing design temperatures. Nothing is calculated yet.

## Calculations (Sprint 4)

- **String layout** per design revision: which modules, how many per string, on which inverter
  input (MPPT).
- **PV string calculation**: temperature-corrected voltages, allowed string lengths, MPPT voltage
  and inverter power checks, DC capacity and DC/AC ratio, using only values from the revision.
  Every result shows its formula, units and inputs. Checks that need country rules (currents,
  fuses, ratio limits) say **NOT CHECKED** until verified rule packs exist.
- Every run is stored permanently with its exact inputs and engine version, flagged when inputs
  change afterwards, and can be re-checked for reproducibility.
- A PASS is a calculation check, never an approval.

## Cable calculations (Sprint 5)

- **Cable tables** (`/equipment/cable-tables`): ampacity, resistance and reactance values typed in
  by your engineers from a named source document, kept separately for India and the US. The
  software ships no cable data. A table is unverified (results WARNING at best) until an engineer
  checks it against the attached source; verifying locks it, and corrections are made on a copy.
  Several tables can be imported at once from a JSON file ("Import from file"); they arrive
  unverified.
- **Cable runs** per design revision: circuit, length, design current and its basis, voltage,
  power factor, table and size, derating factors (each with its source), voltage-drop limit (with
  its source) and the optional short-circuit inputs.
- **Cable calculation**: DC and AC voltage drop, current rating after derating, candidate sizes
  from the table and the adiabatic short-circuit check. Without a table it says "ampacity data
  unavailable — engineer selection required". Protective-device relationships are NOT CHECKED
  in this version. Method: [`docs/engineering-methods/cables.md`](docs/engineering-methods/cables.md).

## Standards and rule packs (Sprint 6)

- **Standards & rules** (`/rules`): the standards source register (metadata and official links
  only) and versioned India and US rule packs. Platform admins (`make platform-admin
  EMAIL=...`) enter each value with its verified source, clause and a hand-worked test case. A
  second admin must approve before the pack is published and locked. Guide:
  [`docs/country-packs/README.md`](docs/country-packs/README.md); design: ADR 0007.
- **On a project**: an engineer picks one published pack for the project's country and confirms
  it applies. Calculation runs then use its design factors and voltage-drop limits, and record
  the exact pack version and content fingerprint. Without a pack, those checks stay NOT CHECKED.
- **Jurisdiction profiles** (`/rules`): reviewed records of a state/DISCOM (India) or AHJ/utility
  (US): adopted code editions with evidence, the submission checklist, and a re-review date. A
  second admin verifies each one. Linking a verified profile on the project page replaces the
  "jurisdiction compliance not verified" label until the profile is withdrawn or overdue. It
  never means the project is compliant or approved. Design: ADR 0008.

## Configuration

All settings come from environment variables, documented in [`.env.example`](.env.example).
In `staging`/`production` the API refuses to start with the placeholder `SECRET_KEY`, a key
shorter than 32 characters, or `CORS_ORIGINS=*`.

## License

Proprietary. © Azra Renewable Private Limited. All rights reserved.

## Draft document packages (Sprint 7)

- On a design revision, **Generate draft package** snapshots the revision and a background
  worker renders: the package index (revision stamp and every open gap), equipment, string and
  cable schedules (PDF and CSV) and a calculation report for the newest run of each module.
  Every page is marked as a draft; checked-by and approved-by stay blank. Design: ADR 0009.
- The package also holds a **template single-line diagram** (PDF sheet, SVG preview and a DXF
  file in millimetres with named layers) drawn from the revision's strings, inverters and cable
  runs, and an unpriced **bill of quantities** (PDF and CSV) from structured quantities only.
  Protection, isolators, earthing and metering are not drawn; the DXF is DXF, not DWG.
  Design: ADR 0010.
- Run the worker locally with `make worker` (docker compose starts a `worker` service). Set
  `JOB_BACKEND=inline` to render inside the API instead.

## Internal QA review (Sprint 8)

- On a design revision, **Submit for review** sends it, with its newest draft package, to an
  independent checker. The checker records a result for each checklist item, raises findings,
  and signs the check; an approving engineer then approves the revision. Nobody can check or
  approve their own submission, and owners and admins can't approve. Approval is an internal
  record only: it is not a permit, interconnection or authority approval. Design: ADR 0011.

## Client review portal (Sprint 8)

- Invite client users as **Client Admin** or **Client Viewer** and choose their client company.
  They see only the **Client portal**, with their own company's projects.
- On the project page, **Client review** shares a revision approved in internal review. The
  client downloads the documents, comments, and a Client Admin accepts them or requests a
  revision. A client decision is the client's review record only: it is not a permit, utility,
  DISCOM or authority approval. Design: ADR 0013.

## Issue and compare (Sprint 8)

- On an approved revision, the **Issue** card lets an approving engineer choose the issue purpose
  (A information, B approval, C construction, D as built), confirm the statement and issue. The
  approved package is rendered again as an issued package with the purpose ticked and the
  prepared, checked and approved names taken from the review sign-offs; no seal or signature is
  added. The revision is then locked. An issue is not a permit, interconnection or authority
  approval. Clients see the issued documents of revisions they reviewed.
- On the project page, **Compare package versions** shows what changed between two packages.
  Design: ADR 0014.

## Plans and project credits (Sprint 9)

- Azra's platform admins manage plans under **Plans & credits (Azra)**: prices, seats and
  credits are data with effective dates, per market (India INR, US USD). Offered plans never
  change; a new price is a new version. Admins start an organisation's plan, record bought
  credits and corrections, and refund charges.
- Owners and admins see **Billing**: plan, balance and every credit movement, with a check that
  the ledger adds up. Credits are used once when a project starts engineering and once for
  each revision marked outside the original scope. Design: ADR 0015.

## Quotes (Sprint 9)

- Each project has a **Quotes and scope** card: scope, deliverables, assumptions, exclusions,
  fee lines with the organisation's own tax rates, validity and project credits needed. A sent
  quote never changes; a change is a new revision. Clients approve or decline in the portal,
  or the team records a purchase order or signed letter. A quote approval is commercial only.
- The **Quotes** page lists every quote and holds the organisation's tax rates, each with its
  source and dates; no rate is built in. Design: ADR 0016.

## Invoices and payments (Sprint 9)

- Azra drafts and issues invoices to organisations and records bank payments; paying an
  invoice adds its project credits once. Invoices are payment requests, not tax invoices.
- Online payment uses Razorpay (India) or Stripe (US) once their keys and webhook secrets are
  set (see `.env.example`); webhooks are signature-checked and recorded once. Azra exports
  issued invoices as CSV for its accountant. Design: ADR 0017.

## Dashboards, team workload and analytics (Sprint 10)

- The home page shows each person's projects, QA findings assigned to them, the QA queue,
  projects by stage, overdue projects, recent activity and this month's usage.
- Managers assign each project's PM, design engineer and QA checker on the project page, and
  see everyone's workload, skills and capacity under **Workload**.
- **Analytics** shows monthly throughput, turnaround, re-issues and QA results, with each
  definition on the page. Engineering hours are not recorded yet and are shown as such.
  Design: ADR 0018.

## Monitoring, alerts and backups (Sprint 10)

- Platform admins see **System health (Azra)**: services, workers, stuck and failed jobs and
  grouped unexpected errors. The `monitor` service emails new problems every 5 minutes.
- `make backup` writes a checksummed database and file backup; `make restore-drill` restores
  it into a scratch database and verifies every table, trigger and file. Runbook:
  `infra/deployment/backup-and-restore.md`. Design: ADR 0019.

## Account security (Sprint 10)

- Under **My account** anyone can turn on **two-step sign-in** with an authenticator app and
  get ten one-time recovery codes. Azra admin pages require it in staging and production.
- The web container sends a strict Content-Security-Policy and other security headers; CI
  checks them and audits Python and npm dependencies for known vulnerabilities.
- Security review and penetration test plan: `docs/security/`. Design: ADR 0020.

## Pilot deployment (Sprint 10)

- `docker-compose.prod.yml` runs the whole platform on one server with automatic HTTPS (Caddy),
  ClamAV virus scanning of every upload, nightly backups and the monitor.
- `infra/deployment/deploy.sh`, `rollback.sh` and `smoke-test.sh` release, roll back and check a
  live site. Step-by-step guide with rollback and support plans:
  `infra/deployment/pilot-deployment.md`. Design: ADR 0021. CI deploys this stack on every change.

## Logo and title block

- Admins upload the organisation logo under **Organisation settings**. Generated sheets carry a
  title block down the right edge, laid out after Azra's drawing template (consultancy with
  logo, client, project, location, sheet title, drawing number, revision table, issue
  purposes). Checked by and approved by stay blank, and no issue purpose is ticked on drafts.
  Design: ADR 0012.
