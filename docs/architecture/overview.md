# Architecture overview

Source: blueprint Part H (sections 21–21.5), Part B (country packs), Part G (data model).

## Shape: modular monolith

One deployable API process and one web app, with strict internal module boundaries so the
calculation, rules and document engines can be split out later if scale requires it.

```
            Browser (React + TS)
                   │  same-origin /api (nginx in Docker, Vite proxy in dev)
                   ▼
        ┌──────────────────────────┐
        │  FastAPI  (apps/api)     │  REST /api/v1, OpenAPI at /api/docs
        │  ─ identity & tenancy    │  Sprint 1
        │  ─ clients, projects     │  Sprint 2
        │  ─ equipment, revisions  │  Sprint 3
        │  ─ QA, portal, billing   │  Sprints 8–9
        └──────┬───────────┬───────┘
               │ imports   │ imports
   ┌───────────▼──┐ ┌──────▼────────┐ ┌──────────────────┐
   │ calculation_ │ │ rules_engine  │ │ document_engine  │
   │ engine       │ │ (IN / US      │ │ (PDF, DXF)       │
   │ (pure, SI)   │ │  packs, data) │ │                  │
   └──────────────┘ └───────────────┘ └──────────────────┘
               │                              │
        PostgreSQL 17                 Redis 7 (job queue, Sprint 7)
                                      File storage: local volume (Sprint 2),
                                      S3-compatible private bucket (Sprint 10)
```

## Module boundaries (blueprint 21.1)

1. Identity and tenancy · 2. CRM and clients · 3. Projects and workflow · 4. Site and document
intake · 5. Equipment catalogue · 6. Design configuration · 7. Calculation engine ·
8. Country/jurisdiction rules · 9. Drawing/document generation · 10. QA and revisions ·
11. Quotes, subscriptions and credits · 12. Notifications and integrations · 13. Audit and analytics.

Each becomes a sub-package of `azra_api` (routers, schemas, services, models) as its sprint
arrives. Engineering maths lives only in `services/calculation_engine` and never imports FastAPI,
SQLAlchemy or anything country-specific.

## The three layers of engineering logic (blueprint 3)

```
shared engineering core  (calculation_engine: formulas, SI units, no country constants)
  + versioned country rule pack          (rules_engine data: IN or US, never both)
  + versioned jurisdiction profile       (state/DISCOM or state/AHJ/utility)
  + project-specific overrides           (reason, user, date recorded)
  = calculation run (immutable: inputs, outputs, warnings, engine + rule versions, git commit)
```

Missing or unverified profile → output labelled “Engineering worksheet — jurisdiction compliance
not verified”. No green compliance status without an approved rule set and complete inputs.

## Cross-cutting decisions in Sprint 0

- **Configuration:** environment variables only, typed via pydantic-settings; staging/production
  refuse placeholder secrets and wildcard CORS.
- **Health:** liveness (`/api/v1/health`) never touches dependencies; readiness
  (`/api/v1/health/ready`) checks PostgreSQL and Redis and returns 503 on failure.
- **Observability:** JSON logs with `X-Request-ID` correlation; error details limited to exception
  class names so driver messages with hosts/credentials are not logged or returned.
- **Security headers:** API sends `nosniff`, `DENY` framing, `no-referrer`, `no-store` and a
  deny-all CSP on JSON responses; nginx adds equivalents for the web app.
- **Migrations:** Alembic with a deterministic constraint naming convention; the API container
  runs `alembic upgrade head` before serving.
- **Tenancy (to build in Sprint 1):** `organization_id` on every customer-owned row, enforced in
  the service layer and tested; PostgreSQL RLS as defence in depth only.

See `decisions/` for the reasoning behind specific choices.
