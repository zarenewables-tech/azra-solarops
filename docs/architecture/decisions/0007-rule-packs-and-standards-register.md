# ADR 0007 — Rule packs and the standards source register

Status: accepted (Sprint 6, part 1) · Date: 2026-12-05

## Context

Blueprint Part B, 10.2 and 20.5 require country and jurisdiction values (design factors,
limits) to come from versioned, tested, reviewed rule packs, never from constants in shared code.
CLAUDE.md rule 8: no rule is active without an exact source, edition, effective date, reviewer,
status and tests. Rule 17: a project uses exactly one country pack at a time.

## Decision

1. **Platform data, platform admins.** `standards_sources`, `rule_packs` and `rule_pack_rules`
   have no `organization_id`. Only users with `users.is_platform_admin` write them (blueprint 6:
   Platform Super Admin does rule-pack administration). The flag is set with
   `make platform-admin EMAIL=...` (audited); no API can grant it. Any signed-in user can read
   the catalogue, the source register and published or retired packs. Drafts stay hidden.
2. **Rule keys are code; values are data.** `calculation_engine/rules.py` lists the rule keys
   the engine understands, the shape and sanity range of each key's parameters, and the
   functions that apply them. Version 1 has three keys:
   `pv.mppt_operating_current_factor`, `pv.mppt_short_circuit_current_factor` and
   `cable.voltage_drop_limit_pct` (per circuit kind). The ranges only catch typing mistakes.
   No values ship with the code.
3. **Publish gate** (`rules_engine/packs.py`). A pack can be submitted only when it has an
   effective-from date and at least one rule. Every rule needs valid parameters, a source marked
   verified in the register, a clause or table reference, and one or more regression test cases
   that all pass. A test case is an input plus the expected output, worked out by hand. It runs
   through `evaluate_case`, which calls the same functions a calculation uses. Duplicates (one
   rule per key, or per circuit kind) are refused.
4. **Two people.** Draft → in review (submitted by A) → published (approved by B ≠ A, with a
   review note). The gate runs again at approval. A database check constraint also enforces
   B ≠ A. At approval the pack's calculation input (`content`), its SHA-256 and the test results
   are frozen.
5. **Immutability.** Database triggers lock published and retired packs. The only change
   allowed is published → retired. Rules can change only while their pack is a draft. A
   correction is a new version (`new-version` copies the rules into a draft and links
   `previous_version_id`).
6. **One pack per project, confirmed by a reviewer.** `project_authority_profiles.rule_pack_id`
   plus who selected it and when. Selecting needs `rule_pack.select`, which goes to the same
   roles as the jurisdiction acknowledgement. The person also confirms a statement. The pack must
   be published, match the project's country, and be effective on the permit submission date
   (today if none is set).
7. **Runs.** The frozen content goes into the run's input snapshot as `rule_pack`. The pack id
   and version go into `calculation_runs.rule_pack_id` and `rule_pack_version`, and the approver,
   selector and effective dates go into the provenance. A run is therefore reproducible from its
   snapshot alone, and changing the selected pack marks earlier results "inputs changed".
   Running with a retired or out-of-date pack is refused (409) until the project picks another
   pack or clears it. Checks that used a rule list its id in `rule_ids` and its source in the
   explanation.
8. **Precedence.** A voltage-drop limit entered on a cable run is a project-specific override
   and wins over the pack (blueprint 3: core + country rules + jurisdiction + project overrides).
9. **Calculation versions** move to 1.1.0 (pv_strings, cables). Version 1.0.0 snapshots carry
   `rule_pack_id: null`. They are still accepted, but only as null.

## Deviations from blueprint 20.5

- `rule_change_requests` is not a separate table. A change is a new draft version with a
  `change_summary`, an independent review and an audit trail, which covers the same need. A
  dedicated request table can follow if Azra wants change requests from people who are not
  admins.
- No layering of packs (national baseline + state overrides). A jurisdiction pack is a complete
  pack. It is simpler to review, and a project still uses exactly one.
- Temperature correction of module current and the string-fuse rule are not in version 1. They
  need inputs that are not captured yet (reverse-current contribution).

## Consequences

- Until Azra administrators enter and approve real rules, every check that needs them stays
  NOT CHECKED, as before. The software cannot invent values.
- The 10 sources from blueprint Part O are seeded as "registered" (not yet checked). Nothing
  can cite them until an administrator verifies the edition and access.
