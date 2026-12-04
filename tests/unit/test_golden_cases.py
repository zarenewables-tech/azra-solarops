"""Runs every Azra-signed golden case (blueprint 25, 26; Sprint 4 done-criterion).

Until Azra engineering supplies signed cases, the case test is skipped with a visible reason.
The harness itself is tested here with a SYNTHETIC case written to a temporary folder (never to
tests/engineering_golden_cases/).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from calculation_engine.golden import compare, load_case, run_case

GOLDEN = Path(__file__).resolve().parents[1] / "engineering_golden_cases"
CASES = sorted(p for p in GOLDEN.iterdir() if p.is_dir() and not p.name.startswith("_"))


@pytest.mark.parametrize("folder", CASES or [None], ids=[p.name for p in CASES] or ["none"])
def test_signed_golden_case_reproduces(folder: Path | None) -> None:
    if folder is None:
        pytest.skip("No Azra-signed golden cases yet (tests/engineering_golden_cases/).")
    case = load_case(folder)
    assert compare(case, run_case(case)) == []


# SYNTHETIC TEST FIXTURE — not design data
SYNTHETIC_CASE = {
    "module": "pv_strings",
    "description": "SYNTHETIC TEST FIXTURE — exercises the harness only",
    "input": {
        "t_cell_min_c": "-5",
        "t_cell_max_c": "70",
        "temperature_source": "SYNTHETIC",
        "modules": [
            {
                "ref": "m1",
                "label": "Synthetic module",
                "verified": True,
                "has_datasheet": True,
                "voc_v": "40",
                "vmp_v": "32",
                "temp_coeff_voc_pct_per_c": "-0.3",
                "temp_coeff_vmp_pct_per_c": "-0.4",
                "max_system_voltage_v": "1000",
            }
        ],
        "inverters": [
            {
                "ref": "i1",
                "label": "Synthetic inverter",
                "verified": True,
                "has_datasheet": True,
                "max_dc_input_voltage_v": "600",
                "mppt_voltage_min_v": "200",
                "mppt_voltage_max_v": "500",
            }
        ],
        "strings": [
            {
                "ref": "s1",
                "inverter_ref": "i1",
                "module_ref": "m1",
                "mppt_number": 1,
                "modules_per_string": 12,
                "parallel_strings": 1,
            }
        ],
    },
    "expected": {
        "values": {"module:Synthetic module|voc_cold": "43.6"},
        "checks": {
            "string:s1 (Synthetic inverter MPPT 1)|string_voc_cold_vs_inverter_max_dc": "PASS"
        },
    },
    "tolerance": {"default_abs": "0.005"},
}


def _write(tmp_path: Path, case: dict[str, object], signed: bool = True) -> Path:
    folder = tmp_path / "synthetic-case"
    folder.mkdir()
    (folder / "case.json").write_text(json.dumps(case), "utf-8")
    if signed:
        (folder / "REVIEW_SIGNOFF.md").write_text("SYNTHETIC — harness test only", "utf-8")
    return folder


def test_harness_accepts_matching_case(tmp_path: Path) -> None:
    case = load_case(_write(tmp_path, SYNTHETIC_CASE))
    assert compare(case, run_case(case)) == []


def test_harness_reports_mismatches(tmp_path: Path) -> None:
    bad = json.loads(json.dumps(SYNTHETIC_CASE))
    bad["expected"]["values"]["module:Synthetic module|voc_cold"] = "43.7"
    bad["expected"]["checks"][
        "string:s1 (Synthetic inverter MPPT 1)|string_voc_cold_vs_inverter_max_dc"
    ] = "FAIL"
    bad["expected"]["values"]["module:Synthetic module|nonexistent"] = "1"
    case = load_case(_write(tmp_path, bad))
    problems = compare(case, run_case(case))
    assert len(problems) == 3
    assert any("43.7" in p for p in problems)


def test_harness_refuses_unsigned_case(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="REVIEW_SIGNOFF"):
        load_case(_write(tmp_path, SYNTHETIC_CASE, signed=False))
