# ADR 0002 — Authentication: server-side sessions, CSRF and role permissions

- **Status:** Accepted (decided by the development team under the owner's standing authorisation, 2026-12-04)
- **Blueprint reference:** Part C section 6, Part H 21 (“secure server-side session or vetted OIDC provider”), Part I 22

## Decision

1. **Server-side sessions** stored in PostgreSQL (`auth_sessions`), not JWTs and not an external
   identity provider for now.
   - The browser gets an opaque random token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure`
     required in staging/production). The database stores only its SHA-256 hash.
   - Absolute lifetime `SESSION_TTL_HOURS` (default 7 days) and idle timeout
     `SESSION_IDLE_MINUTES` (default 12 h). Sign-out and password reset revoke sessions server-side.
2. **Passwords** hashed with Argon2id through `argon2-cffi` (vetted library, no custom scheme).
   Minimum 12 characters. Unknown emails still run a hash check so timing does not reveal accounts.
3. **CSRF**: double-submit token. A readable `azra_csrf` cookie must be echoed in `X-CSRF-Token`
   on every signed-in write and must match the hash stored with the session. In addition, any
   browser write whose `Origin` is not in `CORS_ORIGINS`/`WEB_BASE_URL` is rejected.
4. **Rate limits** in Redis for sign-in (per IP and per email), sign-up, password reset and
   invitation endpoints. If Redis is down the limiter fails open and logs a warning.
5. **Roles and permissions** are a code-level matrix (`azra_api/identity/roles.py`) covering the
   11 organisation roles from blueprint section 6. Platform Super Admin is a user flag that no
   organisation API can set. The blueprint's `role_permissions` table is deferred: a code matrix is
   reviewed, tested and versioned with the endpoints that rely on it. Revisit if customers need
   custom roles.
6. **Tenant isolation**: every organisation route goes through `require_permission`, which loads
   the caller's active membership for `{org_id}`. Non-members get **404** (ids cannot be probed);
   members without the permission get 403. Every query also filters by `organization_id`.
7. **Audit log** is append-only; a PostgreSQL trigger rejects `UPDATE` and `DELETE`.
8. **Email** goes through SMTP. Local development uses Mailpit (`http://localhost:8025`).

## Why not an OIDC provider now

It needs an external account, a monthly cost and owner set-up, and it does not remove the need
for organisation memberships and permissions in our own database. Sessions are simpler to run for
the pilot. SSO for enterprise customers can be added later beside password sign-in.

## Deferred (tracked in `docs/sprint-backlog.md`)

- MFA (TOTP) for owners/admins — the `mfa_enabled` column exists; enrolment is not built yet.
- Breached-password screening.
- Trusting proxy headers only from known proxy IPs in production (`--forwarded-allow-ips`).
- Terms of service and privacy notice text: sign-up records acceptance, but Azra must supply the
  legal documents before launch.
