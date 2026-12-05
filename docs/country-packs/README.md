# Country packs

India (`IN`) and United States (`US`) packs are separate, versioned data sets. A project uses
exactly one published pack. Design: ADR 0007.

Key reminders from blueprint Part B and section 35:
- Published edition ≠ adopted edition. Verify the NEC / NFPA 855 edition per AHJ and permit date.
- India national regulations do not replace state SERC / DISCOM procedures or CEIG thresholds.
- PM-Surya Ghar rules apply only to projects in that residential scheme.
- Unverified jurisdictions produce worksheets labelled “jurisdiction compliance not verified”.
- Standards are copyrighted: store metadata and approved parameters, not standard text.

## How a rule becomes usable (Standards & rules screen)

1. A platform admin (`make platform-admin EMAIL=...` on the server) registers the source:
   publisher, document number, the edition held, amendments, official link, and where the
   licensed copy is kept.
2. The admin checks the edition and access and marks the source **verified**, with a note.
3. The admin creates a draft pack (country, jurisdiction level, effective-from date) and adds
   rules. Each rule needs the value, the source, the clause or table exactly as printed, and a
   test case worked out by hand. The screen lists everything still missing.
4. The admin submits the pack. A **different** platform admin reviews it and approves it with a
   note. The pack is then published and locked.
5. On a project, an engineer chooses the pack and confirms it applies. Calculation runs then
   record the exact pack version and content fingerprint.
6. To correct or update a pack, start a new version. Retiring a pack stops new runs with it;
   earlier runs keep the values they used.

## How a jurisdiction becomes verified (ADR 0008)

1. A platform admin creates a draft **jurisdiction profile** on the Standards & rules screen:
   India profiles name the state/UT and DISCOM; US profiles name the AHJ (and utility).
2. The admin records each **adopted** code edition (for US profiles at least the NEC, `NFPA 70`),
   the date it took effect there, local amendments, and the evidence of adoption. Never copy the
   latest published edition without evidence that the authority adopted it.
3. The admin lists the authority's or utility's submission checklist, each item with where it
   comes from, the evidence documents (link or reference and the date checked), and a re-review
   date.
4. The admin submits it; a **different** admin checks the evidence and verifies it. It is then
   locked; corrections are new versions.
5. On a project, an engineer links the verified profile and confirms it covers the site. The
   unverified label is replaced. If the profile is withdrawn or passes its re-review date, the
   project shows the jurisdiction as expired again.

A verified profile never means the project is compliant, permit-ready or approved.

## Rule keys (calculation engine version 1.1.0)

| Key | Parameters | Used by |
|---|---|---|
| `pv.mppt_operating_current_factor` | `factor` (1–3) | Σ Imp(STC) × factor ≤ inverter max input current per MPPT |
| `pv.mppt_short_circuit_current_factor` | `factor` (1–3) | Σ Isc(STC) × factor ≤ inverter max short-circuit current per MPPT |
| `cable.voltage_drop_limit_pct` | `circuit_kind`, `limit_pct` (0–20) | Cable runs of that kind with no limit of their own |

The ranges only reject typing mistakes; they are not engineering limits.

## Source register

The 10 public sources in blueprint Part O (checked 03 Dec 2026) are seeded as
"registered — not yet checked". No rule values have been entered or verified.
