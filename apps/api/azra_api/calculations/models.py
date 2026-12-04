"""Calculation runs and their results (blueprint 10.1 and 20.4).

Both tables are append-only (database triggers): a run is never edited or deleted, so an issued
document can always point at the exact inputs, engine version and outputs it was based on.
Reviewer sign-off on runs arrives with the approval workflow (Sprint 8) as a separate table.
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum
from calculation_engine.results import CheckStatus


class RunStatus(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class ResultKind(StrEnum):
    VALUE = "value"
    CHECK = "check"


class CalculationRun(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "calculation_runs"
    __table_args__ = (Index("ix_calculation_runs_revision", "design_revision_id", "created_at"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="RESTRICT")
    )
    module_key: Mapped[str] = mapped_column(String(60))
    calculation_version: Mapped[str] = mapped_column(String(30))
    engine_version: Mapped[str] = mapped_column(String(30))
    git_commit: Mapped[str] = mapped_column(String(64))
    country_code: Mapped[str] = mapped_column(String(2))
    jurisdiction_status: Mapped[str] = mapped_column(String(30))
    rule_pack_id: Mapped[str | None] = mapped_column(String(100))
    rule_pack_version: Mapped[str | None] = mapped_column(String(30))
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    input_sha256: Mapped[str] = mapped_column(String(64))
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    warnings: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    errors: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    status: Mapped[RunStatus] = mapped_column(string_enum(RunStatus, "run_status"))


class CalculationResult(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "calculation_results"
    __table_args__ = (Index("ix_calculation_results_run", "calculation_run_id"),)

    calculation_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="RESTRICT")
    )
    kind: Mapped[ResultKind] = mapped_column(string_enum(ResultKind, "result_kind"))
    result_key: Mapped[str] = mapped_column(String(80))
    scope: Mapped[str] = mapped_column(String(300))
    quantity_value: Mapped[str | None] = mapped_column(String(300))
    limit_value: Mapped[str | None] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(20))
    status: Mapped[CheckStatus | None] = mapped_column(string_enum(CheckStatus, "result_status"))
    explanation: Mapped[str] = mapped_column(Text, default="")
    source_reference: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
