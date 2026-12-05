"""The baseline QA checklist: the fifteen categories listed in blueprint section 19.4.

These are review categories, not engineering criteria. They name what a checker looks at; the
organisation's own QA procedure decides how. Organisations can create their own templates.
"""

from __future__ import annotations

BASELINE_NAME = "Baseline QA checklist (blueprint 19.4)"
BASELINE_DESCRIPTION = (
    "The review categories listed in the product blueprint, section 19.4. Adapt them to your "
    "organisation's QA procedure by creating a new template."
)

BASELINE_ITEMS: tuple[tuple[str, str], ...] = (
    ("project_inputs", "Project inputs complete and consistent"),
    ("datasheets", "Datasheets and equipment ratings verified"),
    ("string_checks", "String voltage/current checks"),
    ("inverter_capacity", "Inverter/MPPT capacity checks"),
    ("dc_cables", "DC cable ampacity and voltage drop"),
    ("ac_cables", "AC cable ampacity and voltage drop"),
    ("protection", "Protection schedule and manufacturer limits"),
    ("earthing", "Grounding/earthing/bonding requirements reviewed"),
    ("structure", "Structure/roof and attachment review status documented"),
    ("sld_matches_data", "SLD matches structured project data"),
    ("schedules_match", "Schedules match calculations and drawings"),
    ("jurisdiction_profile", "Country/jurisdiction rule profile checked"),
    ("authority_checklist", "Local utility/DISCOM/AHJ/CEIG checklist completed or marked pending"),
    ("revision_title_block", "Revision, title block and document index correct"),
    ("approval_issue_status", "Engineer approval and customer issue status recorded"),
)


def baseline_items() -> list[dict[str, str]]:
    return [{"key": key, "title": title, "guidance": ""} for key, title in BASELINE_ITEMS]
