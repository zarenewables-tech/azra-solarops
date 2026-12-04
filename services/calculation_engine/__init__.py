"""Deterministic engineering calculation engine (Sprint 4 onward).

No engineering formulas are implemented yet. When they are, each function must:
- take typed inputs with explicit units (SI internally),
- refuse to return PASS when a required input or verified rule/table is missing,
- be covered by unit tests and Azra-reviewed golden cases,
- be reproducible from a stored input snapshot + ENGINE_VERSION + rule-pack version.
"""

ENGINE_VERSION = "0.0.0"
