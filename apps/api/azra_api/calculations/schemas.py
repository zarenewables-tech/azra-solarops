"""Calculation run responses."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from azra_api.calculations.models import RunStatus


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class RunSummary(BaseModel):
    id: uuid.UUID
    design_revision_id: uuid.UUID
    revision_code: str
    module_key: str
    calculation_version: str
    engine_version: str
    git_commit: str
    status: RunStatus
    status_counts: dict[str, int]
    jurisdiction_status: str
    worksheet_label: str
    rule_pack_id: str | None
    rule_pack_version: str | None
    input_sha256: str
    inputs_changed_since: bool
    created_by: PersonRef | None
    created_at: datetime


class RunDetail(RunSummary):
    input_snapshot: dict[str, Any]
    provenance: dict[str, Any]
    output: dict[str, Any] | None
    warnings: list[Any]
    errors: list[Any]


class ReproduceResult(BaseModel):
    run_id: uuid.UUID
    reproduced: bool
    calculation_version_at_run: str
    calculation_version_now: str
    engine_version_at_run: str
    engine_version_now: str
    differences: list[str]
