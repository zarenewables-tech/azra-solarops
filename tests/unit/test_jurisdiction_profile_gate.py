"""Jurisdiction-profile review gate (rules_engine.profiles).

# SYNTHETIC TEST FIXTURE — not design data. Authorities, utilities, editions and links are
# invented placeholders for software tests and are not real jurisdiction requirements.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from rules_engine.profiles import DraftProfile, is_current, profile_problems

TODAY = date(2026, 12, 5)
EVIDENCE = [
    {"label": "SYNTHETIC checklist", "url": "https://example.com/x", "accessed": "2026-12-01"}
]
CHECKLIST = [{"item": "SYNTHETIC application form", "evidence": "SYNTHETIC page 1"}]

# SYNTHETIC TEST FIXTURE — not design data
INDIA = DraftProfile(
    country_code="IN",
    jurisdiction_level="utility",
    state_region="SYNTHETIC State",
    authority_name="",
    utility_name="SYNTHETIC DISCOM",
    review_due_at=date(2027, 6, 1),
    checklist_items=CHECKLIST,
    evidence=EVIDENCE,
)
# SYNTHETIC TEST FIXTURE — not design data
US = DraftProfile(
    country_code="US",
    jurisdiction_level="local",
    state_region="SYNTHETIC State",
    authority_name="SYNTHETIC AHJ",
    utility_name="SYNTHETIC utility",
    review_due_at=date(2027, 6, 1),
    code_editions=[
        {
            "code": "NFPA 70",
            "edition": "0000",
            "adopted_from": "2026-01-01",
            "evidence": "SYNTHETIC adoption notice",
        }
    ],
    checklist_items=CHECKLIST,
    evidence=EVIDENCE,
)


def test_complete_profiles_pass() -> None:
    assert profile_problems(INDIA, TODAY) == []
    assert profile_problems(US, TODAY) == []


def test_india_needs_the_discom_and_evidence() -> None:
    problems = profile_problems(
        replace(INDIA, utility_name="", state_region=" ", evidence=[], checklist_items=[]), TODAY
    )
    assert problems == [
        "The state or region is missing.",
        "The DISCOM (distribution licensee) is missing.",
        "The submission checklist is empty.",
        "At least one evidence document or link is required.",
    ]


def test_us_needs_the_adopted_nec_edition_with_evidence() -> None:
    no_nec = profile_problems(replace(US, code_editions=[]), TODAY)
    assert any("adopted NFPA 70 (NEC) edition is missing" in p for p in no_nec)
    vague = profile_problems(
        replace(US, code_editions=[{"code": "NFPA 70", "adopted_from": "soon"}]), TODAY
    )
    assert "NFPA 70: the adopted edition is missing." in vague
    assert "NFPA 70: the effective date is not a valid date." in vague
    assert "NFPA 70: evidence of adoption is missing." in vague
    assert "The AHJ (authority having jurisdiction) is missing." in profile_problems(
        replace(US, authority_name=""), TODAY
    )


def test_entries_and_review_date() -> None:
    problems = profile_problems(
        replace(
            INDIA,
            checklist_items=[{"item": ""}],
            evidence=[{"label": "", "url": "", "accessed": ""}],
            code_editions=[{"code": "", "edition": "x", "adopted_from": "", "evidence": "y"}],
            review_due_at=TODAY,
        ),
        TODAY,
    )
    for expected in (
        "Checklist item 1 is empty.",
        "Checklist item 1: where it comes from is missing.",
        "Evidence 1: the description is missing.",
        "Evidence 1: the link or document reference is missing.",
        "Evidence 1: the date it was checked is missing.",
        "Code edition 1: the code is missing.",
        "code edition 1: the date it took effect in this jurisdiction is missing.",
        "The re-review date must be in the future.",
    ):
        assert expected in problems
    assert "The re-review date is missing." in profile_problems(
        replace(INDIA, review_due_at=None), TODAY
    )


def test_is_current() -> None:
    assert is_current(date(2027, 1, 1), TODAY)
    assert not is_current(TODAY, TODAY)
    assert not is_current(None, TODAY)
