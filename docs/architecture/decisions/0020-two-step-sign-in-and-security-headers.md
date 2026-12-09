# ADR 0020: Two-step sign-in, browser security headers and dependency audits

- Status: accepted
- Date: 2026-12-09
- Sprint: 10 (part 3)
- Blueprint: 22 (security: authentication, MFA for privileged users, secure headers,
  dependency scanning, penetration testing before launch), 24 (non-functional), Part K Sprint 10

## Context

Before a pilot, the accounts that can see every organisation (Azra platform admins) and the
owners of customer organisations need more than a password. The web container sent only three
security headers, and nginx silently dropped even those on the app and asset routes (an
`add_header` inside a `location` replaces every server-level `add_header`). Nothing checked
dependencies for published vulnerabilities.

## Decision

- **Two-step sign-in with an authenticator app (TOTP, RFC 6238: SHA-1, 6 digits, 30 s).**
  Any user can turn it on under **My account**. Codes one step either side of now are
  accepted for clock drift; the last accepted step is stored so a code cannot be replayed.
  Ten single-use **recovery codes** (`xxxxx-xxxxx`) are shown once; only SHA-256 hashes are
  stored. SMS and email codes are not offered (weaker, and need a paid gateway).
- **The TOTP secret is encrypted at rest** with Fernet, using a key derived from `SECRET_KEY`
  by HKDF-SHA256 with a purpose label. Rotating `SECRET_KEY` therefore makes users set up
  two-step sign-in again; the deployment guide says so.
- **Login becomes two requests when it is on.** `POST /auth/login` with a correct password
  returns a challenge (HMAC-signed user id, expiry and nonce, valid 5 minutes) and **no
  session**. `POST /auth/mfa/verify` with the challenge and a code creates the session. Both
  steps are rate limited per IP; verify is also limited per user. A wrong code is audited
  (`auth.login_failed`, reason `mfa_code`).
- **Turning it on, off, or making new recovery codes needs the password and a current code.**
  Each is audited (`auth.mfa_enabled`, `auth.mfa_disabled`,
  `auth.mfa_recovery_codes_regenerated`). Turning it on signs out every other session of that
  user, so someone already signed in with a stolen password is removed.
- **Azra admin pages require it in staging and production.** `require_platform_admin` returns
  403 with a plain instruction when a platform admin has not turned it on. Local and test
  environments are exempt so development stays simple. Enforcing it for organisation owners is
  left to a later per-organisation setting (owners decide for their own staff).
- **Password reset never signs anyone in** and keeps two-step sign-in on, so a stolen inbox
  alone cannot take over an account protected by it. Losing both the phone and the recovery
  codes needs Azra support, who must verify the person out of band (support plan, part 4).
- **Security headers from one nginx snippet** (`infra/docker/security-headers.conf`) included
  in the server block and in every location that sets its own header: a strict
  `Content-Security-Policy` (only this origin; `data:` images for the QR code; no inline
  script; `frame-ancestors 'none'`), `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy` (camera, microphone, location, payment, USB off) and
  `Cross-Origin-Opener-Policy`. `Strict-Transport-Security` belongs on the TLS proxy (part 4),
  because this container speaks plain HTTP behind it.
- **Dependency audits in CI**: `pip-audit` over the locked runtime Python packages and
  `npm audit --omit=dev --audit-level=high` over the shipped web packages. A newly published
  vulnerability fails CI until the package is updated or the finding is reviewed.

## Consequences

- New migration `20261209_0019_two_step_sign_in`: four columns on `users` and the
  `mfa_recovery_codes` table.
- New dependencies: `cryptography` (Fernet, HKDF) and `segno` (QR code as SVG, no image
  libraries).
- The QR code is generated on the server as an SVG data URI, so the secret never goes to a
  third-party QR service.
- A platform admin must set up two-step sign-in before using Azra admin pages on the pilot.
