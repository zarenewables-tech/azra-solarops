# ADR 0003 — Projects, intake policy and file storage (Sprint 2)

Status: accepted · Date: 2026-12-04

## Context

Blueprint Part K Sprint 2 asks for clients, projects, a six-step wizard, India/US authority fields,
an intake checklist, file uploads and a project timeline. Blueprint 3, 9.1 and 23 require that a
project without a verified jurisdiction profile is labelled “Engineering worksheet — jurisdiction
compliance not verified” and that a reviewer acknowledges this.

## Decisions

1. **One country pack per project, fixed at creation.** `projects.country_code` is `IN` or `US` and
   is not in the update schema. Authority details live in `project_authority_profiles.details`
   (JSONB) validated by a country-specific Pydantic model (`IndiaAuthorityDetails` /
   `USAuthorityDetails`, `extra="forbid"`), so India fields can never be stored on a US project.
2. **Jurisdiction is unverified until Sprint 6.** `verified_status` defaults to `unverified`; no
   endpoint can set `verified`. The reviewer acknowledgement stores who and when, is limited to
   engineering/management roles (`jurisdiction.acknowledge`), and is cleared whenever the authority
   data changes. Acknowledgement never removes the worksheet label.
3. **Intake policy is code, versioned.** `azra_api/projects/intake.py` is a pure function over a
   snapshot with `INTAKE_POLICY_VERSION`. It checks presence of information, never correctness.
   Required items gate Ready for Engineering and later engineering statuses; saving is always
   allowed. Azra engineering should review the required/recommended split (see sprint report).
4. **No approval without sign-off.** `approved_for_issue` and `delivered` are refused until the
   Sprint 8 approving-engineer workflow exists (CLAUDE.md rule 11).
5. **Intake units.** Voltage (V), frequency (Hz) and capacity (W) are stored in SI; the API speaks
   kW for capacity. These are user-entered intake values, never computed.
6. **Files.** `files` rows are metadata; bytes go through a `FileStorage` interface. Sprint 2 ships
   `LocalFileStorage` (Docker volume `api-files`), with exclusive create (originals are never
   overwritten), server-generated keys `{org}/{project}/{file}`, 0600 permissions. A new version is
   a new row that `supersedes_file_id` the old one. Uploads must pass an extension allow-list *and*
   a content signature check; macro-enabled OOXML and archives are refused; the stored MIME type
   comes from the allow-list. Downloads are attachments with `nosniff` and `no-store`, and are
   audited. Malware scanning is not available yet: every file is marked `not_scanned`.
7. **Concurrency invariants are enforced by the database.** Partial unique indexes allow one
   primary contact per client and one successor per file; the API also takes row locks on the
   client / superseded file so concurrent requests fail cleanly instead of racing.
8. **Timeline is append-only.** `project_activity_events` has a trigger that rejects UPDATE/DELETE,
   like `audit_logs`.

## Deviations from the blueprint

- Blueprint 21.2 names S3-compatible storage. A private-bucket backend is deferred to Sprint 10
  (deployment hardening); the interface keeps the switch to a configuration change. Until then
  the API server's disk must be backed up with the database.
- API paths are nested under `/organizations/{org_id}/...` (as in Sprint 1) instead of the
  blueprint's flat `/projects/{id}`, so every request names its tenant and is checked against
  membership before any lookup.
