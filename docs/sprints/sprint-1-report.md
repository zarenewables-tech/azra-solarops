# Sprint 1 report — Identity, tenancy and permissions

- **Date:** 2026-12-04
- **Blueprint sections:** Part C §6 (roles), Part G §20.1 and §20.8 (identity, audit tables), Part H §21.3 (auth endpoints), Part I §22 (security), Part K Sprint 1
- **Status:** Complete. Merged under the owner's standing instruction for the team to approve its own work.

## What works

- **Sign-up** creates a company (organisation) and makes the person its Owner. Country (India or
  US) sets suggested defaults (currency, units) that can be changed later. Terms acceptance is recorded.
- **Sign-in / sign-out** with server-side sessions, CSRF protection, rate limits, idle and absolute expiry.
- **Password reset** by email link (60 minutes, single use, signs out all devices).
- **Invitations** by email with one of 11 roles. New people create an account from the link;
  people with an existing account must sign in as that email first.
- **Team page**: change role, suspend, reactivate, remove, revoke invitations. Only Owners can
  grant or change the Owner role; nobody can change their own role.
- **Organisation settings** page and an **audit log** page (append-only in the database).
- **Isolation**: anyone outside a company gets "not found" for everything inside it.

## Database migration

`migrations/versions/20261204_0001_identity_and_tenancy.py`: organizations, users,
organization_memberships, invitations, auth_sessions, password_reset_tokens, audit_logs, and an
append-only trigger on audit_logs. Upgrade, downgrade and re-upgrade were run against PostgreSQL 17.

## Tests actually run

| Check | Result |
|---|---|
| `uv run ruff check .` / `ruff format --check .` | Clean |
| `uv run mypy` (strict) | No issues in 38 source files |
| `uv run pytest` (real PostgreSQL + Redis) | 76 passed |
| — of which tenant isolation | 4 tests, 10 cross-organisation endpoints all 404, B unchanged |
| — of which role matrix through the API | 8 roles × 5 actions |
| `alembic upgrade head` → `downgrade base` → `upgrade head`, `alembic check` | Clean |
| Web: lint, Prettier, `tsc`, build | Clean |
| Web: Vitest | 16 passed |
| Docker (local): sign-up → invite → email in Mailpit; invite without CSRF → 403 | Passed |

The local web Docker image could not be rebuilt because Docker Hub rate-limited this build
machine. CI's Docker job builds it, and now also runs a sign-up and invitation smoke test
through nginx.

## Gaps and risks

- MFA (authenticator app) for Owners/Admins is not built yet (blueprint asks for it as an option).
- No breached-password check.
- Terms of service and privacy notice text do not exist yet; sign-up only records acceptance.
- Production email needs a real email provider account (see below).
- File-layer isolation will be tested when uploads arrive in Sprint 2.

## Items Azra must supply (not urgent for development)

1. **Terms of service and privacy notice** text, before any real customer signs up.
2. **An email sending account** (for example Amazon SES, Postmark or SendGrid) and a domain
   such as `azrasolarops.com`, before launch. Until then, emails go to the local Mailpit inbox.

## Next sprint

Sprint 2: clients, projects and intake (project wizard, India/US location and authority fields,
intake checklist, file uploads).
