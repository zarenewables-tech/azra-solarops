# Golden case template (for Azra engineering)

Copy this folder to `tests/engineering_golden_cases/<case-id>/` (for example
`in-rooftop-001`), replace every `REPLACE`, and keep only the values you checked yourselves.
Values are decimal strings in the units named in the field (V, A, W, °C, %/°C). The case runs
automatically in CI and must reproduce within the stated tolerance. A case without a completed
`REVIEW_SIGNOFF.md` is refused.

Result keys are `<scope>|<key>`; the easiest way to find them is to run the calculation on the
project in the app and copy the scope and key shown in the stored run's output.
