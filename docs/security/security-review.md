# Security review — pre-pilot (Sprint 10)

- Date: 2026-12-09
- Scope: the code in this repository at the end of Sprint 10 part 3 (API, web app, worker,
  nginx, docker compose, CI).
- Reviewer: the development assistant (internal self-review). **This is not an independent
  assessment.** An independent penetration test is planned before paying customers use the
  platform: see [penetration-test-plan.md](penetration-test-plan.md).
- Method: walk through each area against the blueprint's security requirements (sections 4,
  22 and 24), read the code paths, and cite the automated tests that prove the control. Areas
  are grouped by the OWASP Top 10 (2021) categories as a checklist, not as a certification.

## Summary

No open finding blocks a supervised pilot. Of five findings, two are fixed (F-1 malware
scanning, F-5 forged client addresses) and three remain open with an owner and a plan (table at
the end). The most important for a pilot is the **choice of where files and backups are kept**
(F-2), which depends on Azra's hosting decision.

## Controls checked

### Access control and tenant isolation (A01)

- Every organisation route resolves the caller's **active membership** in the organisation in
  the URL and checks a named permission on the server (`require_permission`); a suspended
  member or another organisation's user gets 404 or 403. Platform-wide pages need
  `is_platform_admin` and, in staging/production, two-step sign-in (ADR 0020).
- Services filter every query by `organization_id` and look up child records through their
  parent project, so an id from another organisation is "not found".
- Tests: `test_tenant_isolation.py`, `test_equipment_design_isolation.py`, the cross-org cases
  in `test_projects.py`, `test_files.py`, `test_quotes.py`, `test_reviews.py`, `test_portal.py`,
  `test_cables.py`, `test_dashboards.py`; the client portal only sees projects shared with that
  client (`test_portal.py`).
- Issued revisions, calculation runs, audit events and issued documents are protected by
  database triggers against update/delete, not only by the API.
- Open: PostgreSQL row-level security as a second layer (F-3).

### Cryptography and secrets (A02)

- Passwords: Argon2id (`argon2-cffi`). Session, CSRF, invitation and reset tokens: 256-bit
  random values; only SHA-256 hashes are stored.
- TOTP secrets are encrypted at rest (Fernet, key from `SECRET_KEY` via HKDF); recovery codes
  are stored as hashes.
- Staging/production refuse to start with the placeholder or a short `SECRET_KEY`, with a
  wildcard CORS origin, without secure cookies, or with the in-memory mail backend
  (`Settings._guard_deployed_environments`).
- `.env.example` only; no credentials in the repository. Payment webhook secrets are verified
  with HMAC in constant time (`billing/payments.py`).
- TLS terminates at the reverse proxy (part 4 adds the production proxy with HSTS).

### Injection (A03)

- All database access goes through SQLAlchemy with bound parameters; no SQL is built from
  user input. Request bodies are validated by Pydantic models, most with `extra="forbid"`.
- The React app renders text, never raw HTML; the Content-Security-Policy forbids inline and
  third-party scripts (ADR 0020), so an injected script would not run.
- Generated PDFs and DXF files are built from structured data by the document engine; no user
  text is evaluated.

### Insecure design (A04)

- Engineering safety rules are enforced in the services (PASS is never approval; missing
  data gives `NOT CHECKED` or "engineer review required"; issue needs an authorised reviewer).
  These are covered by the calculation, rules and review tests.
- Rate limits (Redis) on sign-in, two-step verification (per IP and per user), sign-up,
  password reset, invitation look-up and acceptance, and file uploads. Payment webhooks are not
  rate limited but are rejected without a valid signature.
- Client addresses used by those limits and the audit log cannot be forged by the client
  (F-5, fixed in part 4; ADR 0021).

### Security misconfiguration (A05)

- nginx: `server_tokens off`; security headers on every response from one shared snippet,
  checked in CI on the app, a built asset and the API (this fixed a real gap: nginx dropped the
  server-level headers on the app and asset routes before).
- API documentation pages can be switched off (`ENABLE_API_DOCS=false`), which the deployment
  guide sets for production.
- Cookies: session `HttpOnly`, `SameSite=Lax`, `Secure` in deployed environments; CSRF token
  checked on every state-changing request plus an Origin check (`core/middleware.py`).

### Vulnerable components (A06)

- New in this part: CI runs `pip-audit` on the locked runtime Python packages and
  `npm audit --omit=dev --audit-level=high` on the shipped web packages. Results on
  2026-12-09: **no known vulnerabilities** in either.

### Identification and authentication (A07)

- Two-step sign-in (TOTP + single-use recovery codes) for every user who turns it on, and
  required for Azra platform admins in staging/production (ADR 0020). Replay of a used code is
  refused. Turning it on signs out other sessions.
- Sessions expire after `SESSION_TTL_HOURS` and after `SESSION_IDLE_MINUTES` of inactivity;
  sign-out revokes the session on the server; a password reset revokes every session and does
  not sign in.
- Failed sign-ins and failed second steps are audited with the IP address.
- Open: organisation owners cannot yet require two-step sign-in for their staff (F-4).

### Software and data integrity (A08)

- Uploaded files are stored with a SHA-256 checksum; the restore drill re-checks every
  checksum (ADR 0019). Uploads are limited by size and by an allow-list of file types checked
  by extension **and** file signature.
- Downloads are always `attachment` with `nosniff` and `no-store`, so an uploaded file is never
  rendered as a page on our origin.
- Payment webhooks are accepted only with a valid signature and are idempotent.
- Lockfiles (`uv.lock`, `package-lock.json`) pin every dependency; CI installs with
  `--frozen` / `npm ci`.
- Uploads are scanned by ClamAV before they are stored; infected files are refused and an
  unavailable scanner refuses the upload rather than storing it unscanned (F-1, fixed in part 4;
  ADR 0021).

### Logging and monitoring (A09)

- Structured JSON logs with a request id; secrets, tokens, passwords and payment data are not
  logged. The append-only audit log covers sign-in, membership, role, design, review, issue,
  billing and admin actions.
- Unexpected errors and failed or stuck jobs are grouped and emailed to Azra (ADR 0019),
  without storing error messages or request data.

### Server-side request forgery (A10)

- The server fetches no user-supplied URLs. Outbound calls go only to configured services
  (SMTP, payment providers' APIs, object storage when enabled).

## Open findings

| Id | Finding | Risk for the pilot | Plan | Owner |
| --- | --- | --- | --- | --- |
| F-1 | Uploaded files were not scanned for malware. | Medium | **Fixed (part 4):** ClamAV scans every upload before storage; fail closed. | Done |
| F-2 | Files are kept on the server's disk. The S3-compatible backend and the off-site backup copy depend on the hosting provider. | Medium (data loss if the disk fails between backups) | Decide hosting in part 4; enable object storage and an off-site copy. | Azra (hosting choice), then development |
| F-3 | No PostgreSQL row-level security as a second layer behind the service checks. | Low (service checks are tested on every route) | Add RLS policies on customer tables after the pilot, with tests. | Development, post-pilot |
| F-4 | Organisation owners cannot require two-step sign-in for their own staff. | Low | Per-organisation setting after the pilot, if pilot customers ask. | Development, post-pilot |
| F-5 | A client could set its own address through `X-Forwarded-For` (uvicorn trusted every proxy and nginx appended), getting around per-IP limits and forging audit IPs. Found while preparing the deployment. | Medium | **Fixed (part 4):** Caddy and nginx replace the header; nginx trusts it only from the private network; CI checks it. | Done |

## Needs Azra

- Engage an independent tester for the penetration test before paid launch (plan attached).
- Choose the hosting provider (decides F-2).
- Platform admins: set up two-step sign-in on the first sign-in to the pilot.
