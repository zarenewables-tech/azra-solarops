# Sprint backlog and status

Derived from blueprint Part K (section 27), with acceptance tests from Part J (25.1).
Legend: `[x]` done · `[~]` partial · `[ ]` not started. Update at the end of every sprint.

## Sprint 0 — Repository and engineering governance ✅ (awaiting owner review)

- [x] Inspect existing repository and preserve useful code (`docs/legacy/solar-design-suite-review.md`)
- [x] `CLAUDE.md`, `README.md`, architecture notes, `.env.example`
- [x] Monorepo layout per blueprint 21.2
- [x] Docker Compose: web, API, PostgreSQL, Redis, all with health checks
- [x] Linting, formatting, type checks, tests (ruff, mypy strict, pytest; ESLint, Prettier, tsc, Vitest)
- [x] CI workflow for tests, static checks and Docker health
- [x] Task checklist from the specification (this file)
- [x] Health endpoints: `/api/v1/health`, `/api/v1/health/ready`, web `/healthz`

**Done when:** a developer can clone, configure `.env`, run Docker Compose and open web/API health checks.

## Sprint 1 — Identity, tenancy and permissions ✅

- [x] Authentication approach: server-side sessions (ADR 0002)
- [x] Tables: organizations, users, organization_memberships, invitations, auth_sessions, password_reset_tokens, audit_logs
- [~] `role_permissions` table — replaced by a tested code matrix (ADR 0002)
- [x] Sign-up, sign-in, sign-out, password reset, invite and accept flows (API + web)
- [ ] MFA (TOTP) option for owners/admins — deferred; column exists
- [x] RBAC for the 11 organisation roles + platform-admin flag; organisation-scoped APIs
- [x] CSRF protection, origin check and rate limiting on auth endpoints
- [x] Append-only audit log (database trigger) with audit page
- [x] Tenant-isolation tests at API and service layers; database trigger test
- [x] File-layer isolation tests — added with file uploads in Sprint 2
- [ ] Postgres row-level security as defence in depth — after the pilot (security review F-3)

**Done when:** two test organisations are isolated at API, database/service and file access layers.

## Sprint 2 — Clients, projects and intake ✅ (report: `docs/sprints/sprint-2-report.md`)

- [x] Clients and contacts
- [x] Project create/edit/list/detail; unique (organization_id, project_number); CSV export
- [x] Six-step project wizard with save-as-draft (blueprint 9.1)
- [x] Country (IN/US exactly one), state, AHJ/DISCOM, utility fields; unverified-profile warning + acknowledgement
- [x] Intake completeness checklist; file storage with SHA-256, size limit, extension + signature checks
- [ ] S3-compatible private bucket backend — after the pilot, with the hosting choice (security review F-2; local disk for the pilot)
- [x] Malware scanning — ClamAV, Sprint 10 part 4 (ADR 0021)
- [x] Project activity timeline (append-only) and statuses (blueprint 7.2)

**Done when:** a user can create a complete India or US project record and upload source files.

## Sprint 3 — Equipment catalogue and design revisions

- [x] Manufacturers, equipment models, certifications (evidence-linked)
- [x] Datasheet upload and verification state
- [x] Project equipment snapshots (catalogue changes never mutate issued projects)
- [x] PV system configuration
- [x] Design revisions (R0, R1 …) with supersedes relationship; DB triggers lock superseded/issued revisions
- [ ] Shared Azra-verified equipment library — not scheduled (catalogue is per organisation, ADR 0004)

**Done when:** equipment changes cannot silently mutate a previous revision.

## Sprint 4 — Calculation engine foundations

- [x] Unit conversion library (value + unit, SI internally; m/ft, mm²/kcmil/AWG, °C/°F, W/kW, VA/kVA, Wh/kWh)
- [x] Typed calculation input/output schemas; PASS/FAIL/WARNING/NOT CHECKED/NOT APPLICABLE
- [x] Temperature-corrected Voc/Vmp; string sizing and MPPT voltage checks (blueprint 11)
- [x] DC/AC ratio and inverter capacity checks (ratio limit NOT CHECKED until a rule pack exists)
- [x] calculation_runs persistence (append-only) and reproducibility check
- [x] Golden-case harness and template
- [ ] **Blocked on Azra:** first signed golden cases (needed for the done-criterion)

**Done when:** Azra reviewers approve the first golden cases and results reproduce exactly within agreed tolerances.

## Sprint 5 — Cable calculation modules

- [x] Cable tables per organisation: typed from a named source, source document, verification,
      locked once verified (copy to correct); India and US kept separate (ADR 0006)
- [ ] **Blocked on Azra:** the actual verified ampacity/resistance tables (no data is shipped)
- [x] Derating (engineer-entered factors with sources); DC and single/three-phase AC voltage drop (blueprint 12)
- [x] Optional adiabatic short-circuit check where data supports it
- [x] “ampacity data unavailable — engineer selection required” path
- [x] Cable runs per revision (copied forward, locked with the revision); stored, reproducible runs
- [ ] **Blocked on Azra:** reviewer-verified cable golden cases (needed for the done-criterion)

**Done when:** reviewer-verified cable test cases pass and incomplete data never produces false approval.

## Sprint 6 — Country packs and jurisdiction rules

- [x] Standards source register (seeded from blueprint Part O as metadata only, all "not yet checked")
- [x] Versioned rule packs (India and US separate): effective dates, two-person review, publish gate with per-rule regression tests, immutable once published (ADR 0007)
- [x] Project selects one published pack; runs record pack id, version, content hash and provenance; reproducible from the snapshot
- [ ] **Blocked on Azra:** actual rule values (India national baseline, US code profile) entered from licensed sources and approved by two admins
- [x] State/DISCOM and AHJ/utility jurisdiction profiles: adopted editions, checklist, evidence, re-review date, two-person verification, project link and automatic expiry (ADR 0008)
- [ ] **Blocked on Azra:** verified pilot profile(s) (blueprint 33: Delhi NCR entities; one or two US AHJs)

**Done when:** a project run records the exact rule version used and can be reproduced later.

## Sprint 7 — Drawings and document pack

- [x] Background jobs (RQ, `background_jobs` table) and PDF route (ReportLab) (ADR 0009)
- [x] Template engine and title block (checked/approved left blank; no seals or signatures)
- [x] Equipment, string and cable schedules (PDF + CSV)
- [x] Calculation report PDF; package index with revision stamp and every open gap
- [x] SLD data model, preview and PDF sheet (part 2)
- [x] BOQ from structured data; DXF proof of concept (part 2)

**Done when:** a reviewer can generate a consistent draft package from a reference project.

## Sprint 8 — QA, comments and customer portal

- [x] QA checklist templates (blueprint 19.4); findings; sign-off with identity/role/revision (part 1, ADR 0011)
- [x] Customer invite and secure portal; comments; revision requests (part 2, ADR 0013)
- [x] Immutable issued packages and version compare (part 3, ADR 0014)

**Done when:** a client can review a package and request revision without email/file confusion.

## Sprint 9 — Quotes, subscriptions and credits

- [x] Market-aware plan catalogue (prices as data with effective dates) (part 1, ADR 0015)
- [x] Project-credit ledger, charged once and reconciled (part 1, ADR 0015)
- [x] Quotes and client approval; tax rates as dated data (part 2, ADR 0016)
- [x] India gateway and US provider adapters; webhook idempotency; invoice export (part 3, ADR 0017)

**Done when:** credits are charged once, reconciled and visible to the organisation owner.

## Sprint 10 — Dashboards, monitoring and production hardening (report: `docs/sprints/sprint-10-report.md`)

- [x] PM/management dashboards, workload, QA queue, turnaround analytics (part 1, ADR 0018)
- [x] Error and job monitoring, alerts; backup/restore drill (part 2, ADR 0019)
- [x] Two-step sign-in (required for Azra admins in staging/production), security headers,
      dependency audits in CI, security review and penetration test plan (part 3, ADR 0020)
- [x] Malware scanning (ClamAV), production compose with automatic HTTPS, nightly backups,
      deploy/rollback/smoke-test scripts, pilot guide with rollback and support plans (part 4, ADR 0021)
- [ ] **Blocked on Azra:** hosting account and domain, SMTP account, off-site backup storage,
      alert recipients, independent penetration test
- [ ] Object storage backend — after the pilot (security review F-2)

**Done when:** pilot customers can use the platform on live projects with support and rollback plans.

## Sprint 11 — BESS worksheet (Release 1.1)

- [ ] Load profile import; battery/PCS catalogue; energy/power/duration/EOL calculations (blueprint 16)
- [ ] BESS schedule and report; NFPA 855 / India BESS references via rule packs
- [ ] Mandatory engineer and specialist review checklist

**Done when:** at least two BESS examples are reviewed by qualified engineers and every non-automated safety issue is flagged.

## Release 1 acceptance tests (blueprint 25.1) — tracked across sprints

- [ ] India C&I rooftop project with DISCOM/state profile or marked unverified (S2, S6)
- [ ] US C&I rooftop project with AHJ/utility/code profile or marked unverified (S2, S6)
- [ ] A project cannot mix India and US rule packs (S2, S6)
- [ ] Module/inverter data with datasheet evidence (S3)
- [ ] String sizing shows cold Voc / hot Vmp and refuses false PASS on missing inputs (S4)
- [ ] Cable sizing shows ampacity source, derating, allowable ampacity and VD (S5)
- [ ] Cable size cannot be approved without ampacity table / installation conditions (S5)
- [ ] SLD consistent with structured equipment and string data (S7)
- [x] Checker can reject a revision and create findings (S8)
- [ ] Revision creates new immutable calculation and document version (S3, S7)
- [ ] Customer can comment/approve without seeing other customers' projects (S1, S8)
- [ ] Package includes revision, project identity, document index, country-pack label (S7)
- [ ] Rule-pack changes do not modify old calculations (S6)
- [ ] Every final issue requires authorised sign-off (S8)
