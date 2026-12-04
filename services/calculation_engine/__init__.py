"""Deterministic engineering calculation engine (blueprint Part E).

Every function here:
- takes typed inputs with explicit units (SI internally, datasheet units converted explicitly),
- refuses to return PASS when a required input or verified rule/table is missing,
- is covered by unit tests and, before release, Azra-reviewed golden cases,
- is reproducible from a stored input snapshot + ENGINE_VERSION + calculation version.

No FastAPI or SQLAlchemy imports and no country constants belong in this package.
"""

ENGINE_VERSION = "0.1.0"
