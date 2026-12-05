"""Jurisdiction-profile review gate (blueprint 3, 4.2, 4.6, 5.2, 5.5, 20.5, 33, 35).

A profile records what a competent reviewer confirmed for one jurisdiction. It can be sent for
review only when it says which authority and utility it covers, cites evidence for every claim,
lists the submission checklist, and sets a re-review date. The India and US requirements differ:

- India (state/DISCOM): the state and the DISCOM are named. National regulations do not replace
  state SERC/DISCOM procedures, so the profile needs the DISCOM's own checklist and evidence.
- US (AHJ/utility): the AHJ is named and the **adopted** NFPA 70 (NEC) edition is recorded with
  the date it took effect there and evidence of adoption. The published edition is not the
  adopted edition.

The software checks completeness only. Whether the evidence is right is the reviewer's call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

NEC = "NFPA 70"


@dataclass(frozen=True)
class DraftProfile:
    country_code: str
    jurisdiction_level: str
    state_region: str
    authority_name: str
    utility_name: str
    review_due_at: date | None
    code_editions: list[dict[str, Any]] = field(default_factory=list)
    checklist_items: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)


def _text(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    return value.strip() if isinstance(value, str) else ""


def profile_problems(profile: DraftProfile, today: date) -> list[str]:
    """Everything that stops this draft from going to review, in plain words."""
    problems: list[str] = []
    if not profile.state_region.strip():
        problems.append("The state or region is missing.")
    if profile.country_code == "IN":
        if not profile.utility_name.strip():
            problems.append("The DISCOM (distribution licensee) is missing.")
    else:
        if not profile.authority_name.strip():
            problems.append("The AHJ (authority having jurisdiction) is missing.")
        nec = [c for c in profile.code_editions if _text(c, "code") == NEC]
        if not nec:
            problems.append(
                f"The adopted {NEC} (NEC) edition is missing. Record the edition this AHJ"
                " enforces, not the latest published one."
            )
    for n, entry in enumerate(profile.code_editions, start=1):
        name = _text(entry, "code") or f"code edition {n}"
        if not _text(entry, "code"):
            problems.append(f"Code edition {n}: the code is missing.")
        if not _text(entry, "edition"):
            problems.append(f"{name}: the adopted edition is missing.")
        if not _text(entry, "adopted_from"):
            problems.append(f"{name}: the date it took effect in this jurisdiction is missing.")
        else:
            try:
                date.fromisoformat(_text(entry, "adopted_from"))
            except ValueError:
                problems.append(f"{name}: the effective date is not a valid date.")
        if not _text(entry, "evidence"):
            problems.append(f"{name}: evidence of adoption is missing.")
    if not profile.checklist_items:
        problems.append("The submission checklist is empty.")
    for n, item in enumerate(profile.checklist_items, start=1):
        if not _text(item, "item"):
            problems.append(f"Checklist item {n} is empty.")
        if not _text(item, "evidence"):
            problems.append(f"Checklist item {n}: where it comes from is missing.")
    if not profile.evidence:
        problems.append("At least one evidence document or link is required.")
    for n, ev in enumerate(profile.evidence, start=1):
        if not _text(ev, "label"):
            problems.append(f"Evidence {n}: the description is missing.")
        if not _text(ev, "url"):
            problems.append(f"Evidence {n}: the link or document reference is missing.")
        if not _text(ev, "accessed"):
            problems.append(f"Evidence {n}: the date it was checked is missing.")
    if profile.review_due_at is None:
        problems.append("The re-review date is missing.")
    elif profile.review_due_at <= today:
        problems.append("The re-review date must be in the future.")
    return problems


def is_current(review_due_at: date | None, today: date) -> bool:
    """A verified profile is current until its re-review date (exclusive)."""
    return review_due_at is not None and today < review_due_at
