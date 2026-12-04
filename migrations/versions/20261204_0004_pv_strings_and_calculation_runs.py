"""Sprint 4: PV string layout per revision, append-only calculation runs and results.

Revision ID: 3f6a9b1c8e25
Revises: 8d41c7e2f9a3
Create Date: 2026-12-04 09:31:10.812035+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3f6a9b1c8e25"
down_revision: str | None = "8d41c7e2f9a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calculation_runs",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("design_revision_id", sa.UUID(), nullable=False),
        sa.Column("module_key", sa.String(length=60), nullable=False),
        sa.Column("calculation_version", sa.String(length=30), nullable=False),
        sa.Column("engine_version", sa.String(length=30), nullable=False),
        sa.Column("git_commit", sa.String(length=64), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("jurisdiction_status", sa.String(length=30), nullable=False),
        sa.Column("rule_pack_id", sa.String(length=100), nullable=True),
        sa.Column("rule_pack_version", sa.String(length=30), nullable=True),
        sa.Column("input_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("input_sha256", sa.String(length=64), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("errors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "completed",
                "failed",
                name="run_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_calculation_runs_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["design_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_calculation_runs_design_revision_id_design_revisions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_calculation_runs_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_calculation_runs_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calculation_runs")),
    )
    op.create_index(
        op.f("ix_calculation_runs_organization_id"),
        "calculation_runs",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_calculation_runs_revision",
        "calculation_runs",
        ["design_revision_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "calculation_results",
        sa.Column("calculation_run_id", sa.UUID(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "value",
                "check",
                name="result_kind",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("result_key", sa.String(length=80), nullable=False),
        sa.Column("scope", sa.String(length=300), nullable=False),
        sa.Column("quantity_value", sa.String(length=300), nullable=True),
        sa.Column("limit_value", sa.String(length=60), nullable=True),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "PASS",
                "FAIL",
                "WARNING",
                "NOT CHECKED",
                "NOT APPLICABLE",
                name="result_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=True,
        ),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("source_reference", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["calculation_run_id"],
            ["calculation_runs.id"],
            name=op.f("fk_calculation_results_calculation_run_id_calculation_runs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_calculation_results_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_calculation_results_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calculation_results")),
    )
    op.create_index(
        op.f("ix_calculation_results_organization_id"),
        "calculation_results",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_calculation_results_run", "calculation_results", ["calculation_run_id"], unique=False
    )
    op.create_table(
        "pv_strings",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("design_revision_id", sa.UUID(), nullable=False),
        sa.Column("inverter_snapshot_id", sa.UUID(), nullable=False),
        sa.Column("module_snapshot_id", sa.UUID(), nullable=False),
        sa.Column("lineage_id", sa.UUID(), nullable=False),
        sa.Column("mppt_number", sa.Integer(), nullable=False),
        sa.Column("modules_per_string", sa.Integer(), nullable=False),
        sa.Column("parallel_string_count", sa.Integer(), nullable=False),
        sa.Column("orientation_group", sa.String(length=60), nullable=True),
        sa.Column("tilt_degrees", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "modules_per_string >= 1", name=op.f("ck_pv_strings_modules_per_string_positive")
        ),
        sa.CheckConstraint("mppt_number >= 1", name=op.f("ck_pv_strings_mppt_number_positive")),
        sa.CheckConstraint(
            "parallel_string_count >= 1", name=op.f("ck_pv_strings_parallel_string_count_positive")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_pv_strings_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["design_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_pv_strings_design_revision_id_design_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["inverter_snapshot_id"],
            ["project_equipment_snapshots.id"],
            name=op.f("fk_pv_strings_inverter_snapshot_id_project_equipment_snapshots"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["module_snapshot_id"],
            ["project_equipment_snapshots.id"],
            name=op.f("fk_pv_strings_module_snapshot_id_project_equipment_snapshots"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_pv_strings_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_pv_strings_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pv_strings")),
    )
    op.create_index(
        op.f("ix_pv_strings_organization_id"), "pv_strings", ["organization_id"], unique=False
    )
    op.create_index("ix_pv_strings_revision", "pv_strings", ["design_revision_id"], unique=False)

    # Strings follow the same lock as other revision children (function from revision 0003).
    op.execute(
        """
        CREATE TRIGGER pv_strings_locked_revision
        BEFORE INSERT OR UPDATE OR DELETE ON pv_strings
        FOR EACH ROW EXECUTE FUNCTION design_block_locked_children();
        """
    )
    # Calculation runs and results are immutable records.
    op.execute(
        """
        CREATE FUNCTION calculation_block_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("calculation_runs", "calculation_results"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION calculation_block_change();
            """
        )


def downgrade() -> None:
    for table in ("calculation_runs", "calculation_results"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS calculation_block_change()")
    op.execute("DROP TRIGGER IF EXISTS pv_strings_locked_revision ON pv_strings")
    op.drop_index("ix_pv_strings_revision", table_name="pv_strings")
    op.drop_index(op.f("ix_pv_strings_organization_id"), table_name="pv_strings")
    op.drop_table("pv_strings")
    op.drop_index("ix_calculation_results_run", table_name="calculation_results")
    op.drop_index(op.f("ix_calculation_results_organization_id"), table_name="calculation_results")
    op.drop_table("calculation_results")
    op.drop_index("ix_calculation_runs_revision", table_name="calculation_runs")
    op.drop_index(op.f("ix_calculation_runs_organization_id"), table_name="calculation_runs")
    op.drop_table("calculation_runs")
