# Penetration test plan

- Prepared: 2026-12-09 (Sprint 10 part 3)
- Purpose: an **independent** security test of Azra SolarOps before paying customers use it
  (blueprint 22). The internal review is in [security-review.md](security-review.md); this
  plan tells the tester what to test and how.
- Status: **waiting for Azra to engage a tester.** Nothing here has been run by an outside
  party yet.

## Who should test

An independent firm or consultant with web application testing experience, not the people who
built the platform. For Indian customers, a CERT-In empanelled auditor may be expected by some
clients; Azra should confirm whether any pilot customer's contract asks for one.

## Environment

- A **staging** deployment that matches production (same compose file, TLS proxy, nginx
  headers, `APP_ENV=staging`) but with its own database, storage and secrets. **Never test
  against production or real customer data.**
- Mail goes to a test mailbox; payment providers in **test mode** only.
- Before the test: a fresh backup and a passed restore drill, so staging can be reset.

## Test accounts (synthetic only)

Azra creates these in staging and shares them with the tester through a password manager, never
by email or chat:

| Account | Purpose |
| --- | --- |
| Organisation A owner, admin, project manager, design engineer, QA checker, viewer | role and permission boundaries inside one organisation |
| Organisation B owner and design engineer | tenant isolation (A must never see B and vice versa) |
| A client-portal user for a client of organisation A | portal limits |
| A platform admin with two-step sign-in on | Azra admin pages |
| A platform admin with two-step sign-in off | must be refused on admin pages |

Each organisation gets a few synthetic projects (labelled as such), design revisions, an issued
package, quotes and an invoice, so every area has data to attack.

## In scope

1. **Authentication**: sign-in, sign-out, sign-up, password reset, invitations, session expiry,
   cookie flags, CSRF, two-step sign-in (bypass, replay, brute force of codes and recovery
   codes, challenge tampering or reuse), rate limits.
2. **Authorisation and tenant isolation**: every `/api/v1/organizations/{org}/…` route with ids
   from the other organisation; role escalation (e.g. a viewer changing a design, a design
   engineer issuing, a client user reaching internal data); platform-admin routes as a normal
   user; changing one's own role or membership.
3. **Engineering record integrity**: editing or deleting an issued revision, calculation run,
   audit event or issued document through the API; issuing without an authorised review.
4. **Files**: upload type and signature checks, oversized files, path tricks in filenames,
   downloading another organisation's file, content served inline, stored script in names.
5. **Documents**: injection through project, client or equipment text into generated PDFs and
   DXF files.
6. **Billing**: forged or replayed payment webhooks, changing plan prices or credits as a
   customer, invoice access across organisations.
7. **Web app**: stored and reflected XSS, Content-Security-Policy effectiveness, clickjacking,
   open redirects (`from` after sign-in), sensitive data in the browser storage.
8. **Infrastructure exposed to the internet**: TLS configuration, security headers, exposed
   ports (only 443 should be open), API docs disabled in production settings, error pages that
   leak details.

## Out of scope

- Denial-of-service and load tests (agree separately if needed).
- Social engineering of Azra staff; physical access.
- The hosting provider's own infrastructure; Razorpay and Stripe systems.

## Rules of engagement

- Testing window and source IP addresses agreed in writing in advance; Azra can stop the test
  at any time.
- Findings that expose data are reported immediately, not only in the final report.
- The tester keeps no copy of data after the report, and uses only the synthetic accounts.

## Report expected

For each finding: title, affected route or screen, steps to reproduce, evidence, severity
(CVSS v3.1 or v4.0 score and vector) and suggested fix. Plus a summary for Azra management.

## After the test

1. Every critical and high finding is fixed before paid launch, with a regression test.
2. Medium findings are fixed or accepted in writing by Azra with a date.
3. The tester re-tests the fixes; the security review is updated with the results.
