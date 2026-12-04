"""Guards for Sprint 0 governance: configuration documented, secrets absent,
country packs kept separate. These protect the rules in CLAUDE.md."""

from __future__ import annotations

import re
from pathlib import Path

from azra_api.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _env_example_keys() -> set[str]:
    keys = set()
    for line in (ROOT / ".env.example").read_text().splitlines():
        match = re.match(r"^([A-Z][A-Z0-9_]*)=", line)
        if match:
            keys.add(match.group(1))
    return keys


def test_every_api_setting_is_documented_in_env_example() -> None:
    documented = _env_example_keys()
    missing = {name.upper() for name in Settings.model_fields} - documented

    assert not missing, f"Add these to .env.example: {sorted(missing)}"


def test_env_file_is_git_ignored() -> None:
    ignored = (ROOT / ".gitignore").read_text().splitlines()

    assert ".env" in ignored


def test_claude_md_contains_all_twenty_non_negotiable_rules() -> None:
    text = (ROOT / "CLAUDE.md").read_text()
    numbered = re.findall(r"^(\d+)\. ", text, flags=re.MULTILINE)

    assert [str(n) for n in range(1, 21)] == numbered[:20]


def test_india_and_us_template_packs_are_separate_directories() -> None:
    assert (ROOT / "templates" / "india").is_dir()
    assert (ROOT / "templates" / "us").is_dir()


def test_no_engineering_golden_values_committed_without_review() -> None:
    """Golden cases must come from Azra reviewers (blueprint section 25/26).
    Until a case carries a reviewer sign-off file, the folder holds only its README."""
    folder = ROOT / "tests" / "engineering_golden_cases"
    case_dirs = [p for p in folder.iterdir() if p.is_dir()]
    for case in case_dirs:
        assert (case / "REVIEW_SIGNOFF.md").exists(), f"{case.name} has no reviewer sign-off"
