# ADR 0008 — Jurisdiction profiles (state/DISCOM, AHJ/utility)

Status: accepted (Sprint 6, part 2) · Date: 2026-12-05

## Context

Blueprint sections 3, 4.4, 10.1 and 23 and Part K Sprint 6 require a project's jurisdiction to be
"verified" only against a reviewed record of that jurisdiction's adopted code editions, utility
or DISCOM process and submission checklist, with evidence and a review date. Until then every
output is labelled "Engineering worksheet — jurisdiction compliance not verified". Published
edition is not adopted edition (CLAUDE.md), so the record must hold the edition the authority
adopted, with evidence, and never infer it.

## Decision

1. **Platform data, versioned like rule packs.** `jurisdiction_profiles` has no
   `organization_id`; platform admins write it, any signed-in user reads verified and withdrawn
   profiles. One row per version (`profile_key` + `profile_version`), with
   `previous_version_id`. Status: draft → in review → verified → withdrawn.
2. **Review gate** (`rules_engine/profiles.py`, pure and unit-tested). A draft can be submitted
   only when:
   - India: state/UT and DISCOM are named. US: AHJ is named and an `NFPA 70` (NEC) edition entry
     exists.
   - every code-edition entry has an edition, an in-effect-from date and evidence;
   - the checklist is non-empty and every item says where it comes from;
   - every evidence entry has a description, a link or document reference, and the date checked;
   - a re-review date in the future is set.
   The gate lists every problem; the screen shows them. It does not judge whether the content is
   right. That is the reviewer's job.
3. **Two people.** The verifier must differ from the submitter (API check and database check
   constraint `verified_is_reviewed`). A database trigger locks verified and withdrawn rows; a
   correction is a new version.
4. **Project link.** `project_authority_profiles.profile_id` points at one profile. Linking needs
   `jurisdiction.acknowledge` and the reviewer's confirmation statement, and is refused (409)
   unless the profile is verified, for the project's country, and not past its re-review date.
   Linking sets the project's jurisdiction status to verified. Changing the project's authority
   details unlinks it.
5. **Expiry is computed, not stored.** If the linked profile is withdrawn or passes its re-review
   date, the project's effective status is EXPIRED: the unverified label returns, intake and
   calculation runs use that status, and the page says why. Runs record the linked profile in
   their provenance.
6. **No content ships.** No profile is seeded. The pilot profiles in blueprint 33 (Delhi NCR
   DISCOMs; one or two US AHJs) must be entered and verified by Azra with evidence.

## Consequences

- A "verified" jurisdiction only means a reviewed, in-date profile is linked. It never makes a
  project compliant, permit-ready or approved (CLAUDE.md rule 11); the screen says so.
- Profiles do not yet feed calculations directly. A profile can recommend a rule pack; the
  project still selects its one pack explicitly (ADR 0007).
- Checklist items are text with a source, not machine-checked requirements. Turning them into
  intake checks is later work.
