# Sprint 6 report — Country packs and jurisdiction rules

Blueprint: Part K Sprint 6; sections 3, 4.4, 5.4, 6, 10.1, 10.2, 11, 12, 20.5, 34, 35.
Done-criterion: *a project run records the exact rule version used and can be reproduced later.*
Status: **done-criterion met in software.** A run with a selected pack stores the pack id,
version, content SHA-256, effective dates, approver and selector, and reproduces from its
snapshot alone, even after the pack is retired. **Rule values are blocked on Azra.** No values
ship, and nothing can be published without a verified source and two administrators.
Part 2 (state/DISCOM and AHJ/utility jurisdiction profiles) is at the end of this report.

## What works

- **Standards source register** (`/rules`): metadata and official links only. The 10 sources
  from blueprint Part O are seeded as "registered — not yet checked". Platform admins add
  sources and verify, supersede or reopen them with a note. A verified source is locked until
  it is reopened.
- **Rule packs**: one row per version, India and US separate. Each pack has an effective date
  range, scope and jurisdiction level/key. Platform admins add rules from the engine's catalogue
  (`calculation_engine/rules.py`: two MPPT design factors and a voltage-drop limit per circuit
  kind). Each rule has its value, verified source, clause and hand-worked test cases. The publish
  gate (`rules_engine/packs.py`) lists every problem. Submit → a different admin approves →
  published, with the content, hash and test report frozen. Retire, and new version. Locked by
  database triggers and a check constraint (approver ≠ submitter).
- **Project selection**: an engineer (`rule_pack.select`) picks one published pack for the
  project's country that is effective on the permit date (or today) and confirms a statement
  that it applies. If the pack is later retired or goes out of date, the project page says so
  and new runs are refused until another pack is chosen.
- **Calculations** (pv_strings 1.1.0, cables 1.1.0): with a pack, the MPPT current checks compare
  Σ I(STC) × factor with the inverter limits. Unverified equipment still downgrades a PASS to
  WARNING. Cable runs without their own limit use the pack's limit for their circuit kind. Each
  check lists the rule id and source. Without a pack the behaviour is unchanged (NOT CHECKED).
- **Platform admin** is granted only from the server: `make platform-admin EMAIL=...`
  (audited).
- Screens checked in a real browser against a live API: register and verify a source, create a
  pack, add a rule, see the test pass, submit, approve as a second admin, select on a project.
  Desktop and phone width.

## Database migration

`migrations/versions/20261205_0006_rule_packs_and_standards_register.py` (revision
`8d4f1a6c2b37`, follows `7c2e5d9a4b16`): `standards_sources` (+10 seeded rows), `rule_packs`,
`rule_pack_rules`, rule-pack lock triggers, and `project_authority_profiles.rule_pack_id`,
`rule_pack_selected_by` and `rule_pack_selected_at`. Upgrade, downgrade and re-upgrade were run
on PostgreSQL 17. `alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 240 passed, 1 skipped (no signed golden cases), 1 deselected (integration).
  New: `tests/unit/test_rule_packs_in_engine.py` (pack factors and limits in both modules,
  precedence, NOT CHECKED paths, validation), `tests/unit/test_rule_pack_gate.py` (every gate
  problem, failing and malformed cases, hashing, effective window),
  `apps/api/tests/test_rules.py` (admin-only writes, source workflow, gate and independent
  approval, database locks, versioning, retire, project selection by country, effective date and
  role, run records pack and reproduces after retirement).
- `npm test`: 51 passed (new `rules.test.tsx`: read-only view, source verification, gate list
  and rule form body, self-approval blocked, project confirmation, unusable pack).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra

1. Choose at least two platform administrators (one enters, another approves).
2. Buy or obtain the licensed standards and record which edition you hold. Then verify the
   sources and enter the values: the India national baseline and the US NEC edition per
   jurisdiction.
3. For each value, a hand-worked test case from the engineer who checked it.

## Gaps and risks

- No `rule_change_requests` table; changes are new draft versions with review (ADR 0007).
- Rule keys cover MPPT design factors and voltage-drop limits only. Derating, protective-device
  and string-fuse rules need further inputs and keys.

---

# Part 2 — Jurisdiction profiles

Design: ADR 0008. **Software done; profile content blocked on Azra.** No profile ships.

## What works

- **Profiles** (`/rules`, `/rules/jurisdictions/{id}`): platform admins create a draft for India
  (state/UT + DISCOM) or the US (AHJ + utility), with adopted code editions (edition, effective
  date, local amendments, evidence), the submission checklist with sources, evidence documents
  and a re-review date. The review gate lists every missing item. Submit → a different admin
  verifies with a note → locked. Return to draft, withdraw, new version.
- **Project link**: on the project page an engineer links a verified, in-date profile of the
  project's country and confirms it covers the site. Drafts and overdue profiles are not
  offered, and the API refuses them anyway. The banner then names the profile, who linked it and
  its review date, and says plainly that this is not compliance or approval.
- **Expiry**: a withdrawn or overdue profile turns the project back to "expired": the unverified
  label returns, and intake and calculation runs see the expired status. Changing the authority
  details unlinks the profile. Runs record the linked profile in their provenance.

## Database migration

`migrations/versions/20261205_0007_jurisdiction_profiles.py` (revision `5b9e3c7a1d42`, follows
`8d4f1a6c2b37`): `jurisdiction_profiles`, the lock trigger, the `verified_is_reviewed` check, and
`project_authority_profiles.profile_id`. Upgrade, downgrade and re-upgrade run on PostgreSQL 17;
`alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 249 passed, 1 skipped (no signed golden cases), 1 deselected (integration).
  New: `tests/unit/test_jurisdiction_profile_gate.py` (India and US gate problems, editions,
  evidence, review date, currency) and `apps/api/tests/test_jurisdiction_profiles.py` (admin-only
  writes, gate and independent verification, database lock, linking by country/status/role,
  expiry by withdrawal and by date, unlink on authority change).
- `npm test`: 56 passed (new: profiles list, review gate, verify with note, self-verification
  blocked, link with confirmation, overdue and draft profiles hidden, expired profile explained).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra

4. Verified pilot profiles (blueprint 33): Delhi NCR DISCOM(s), and one or two US AHJs, with the
   adopted NEC edition and evidence for each.

## Gaps and risks

- Checklist items are reviewed text, not automated intake checks.
- A profile's recommended rule pack is informational; the project still selects its pack.
