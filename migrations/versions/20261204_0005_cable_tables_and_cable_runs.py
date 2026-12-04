"""Sprint 5: organisation cable tables (locked once verified) and cable runs per revision.

Revision ID: 7c2e5d9a4b16
Revises: 3f6a9b1c8e25
Create Date: 2026-12-04 10:00:11.159196+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7c2e5d9a4b16"
down_revision: str | None = "3f6a9b1c8e25"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_CATEGORIES = (
    "site_plan",
    "roof_plan",
    "site_survey",
    "existing_electrical_drawing",
    "load_profile",
    "utility_bill",
    "equipment_datasheet",
    "photo",
    "notes",
    "certificate_evidence",
    "other",
)
NEW_CATEGORIES = (*OLD_CATEGORIES[:-1], "cable_table_source", "other")


def _categories(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.create_table(
        "cable_tables",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("source_reference", sa.String(length=500), nullable=False),
        sa.Column("source_file_id", sa.UUID(), nullable=True),
        sa.Column(
            "conductor_material",
            sa.Enum(
                "copper",
                "aluminium",
                name="conductor_material",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("insulation", sa.String(length=120), nullable=False),
        sa.Column("conductor_temp_rating_c", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("installation_method", sa.String(length=300), nullable=False),
        sa.Column("ampacity_basis", sa.String(length=500), nullable=False),
        sa.Column("resistance_basis", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "verification_status",
            sa.Enum(
                "unverified",
                "verified",
                "rejected",
                name="cable_table_verification",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("verification_note", sa.String(length=500), nullable=True),
        sa.Column("verified_by", sa.UUID(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("copied_from_id", sa.UUID(), nullable=True),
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
            "country_code IN ('IN', 'US')", name=op.f("ck_cable_tables_country_code_known")
        ),
        sa.ForeignKeyConstraint(
            ["copied_from_id"],
            ["cable_tables.id"],
            name=op.f("fk_cable_tables_copied_from_id_cable_tables"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_cable_tables_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_cable_tables_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_file_id"],
            ["files.id"],
            name=op.f("fk_cable_tables_source_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_cable_tables_verified_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cable_tables")),
        sa.UniqueConstraint("organization_id", "name", name="uq_cable_table_org_name"),
    )
    op.create_index(
        op.f("ix_cable_tables_organization_id"), "cable_tables", ["organization_id"], unique=False
    )
    op.create_table(
        "cable_table_rows",
        sa.Column("cable_table_id", sa.UUID(), nullable=False),
        sa.Column("size_label", sa.String(length=40), nullable=False),
        sa.Column("area_mm2", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("base_ampacity_a", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("resistance_ohm_per_km", sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column("reactance_ohm_per_km", sa.Numeric(precision=14, scale=6), nullable=True),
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
        sa.CheckConstraint("area_mm2 > 0", name=op.f("ck_cable_table_rows_area_positive")),
        sa.CheckConstraint(
            "base_ampacity_a IS NULL OR base_ampacity_a > 0",
            name=op.f("ck_cable_table_rows_ampacity_positive"),
        ),
        sa.CheckConstraint(
            "reactance_ohm_per_km IS NULL OR reactance_ohm_per_km >= 0",
            name=op.f("ck_cable_table_rows_x_non_negative"),
        ),
        sa.CheckConstraint(
            "resistance_ohm_per_km IS NULL OR resistance_ohm_per_km > 0",
            name=op.f("ck_cable_table_rows_r_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["cable_table_id"],
            ["cable_tables.id"],
            name=op.f("fk_cable_table_rows_cable_table_id_cable_tables"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_cable_table_rows_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_cable_table_rows_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cable_table_rows")),
        sa.UniqueConstraint("cable_table_id", "size_label", name="uq_cable_row_size"),
    )
    op.create_index(
        op.f("ix_cable_table_rows_cable_table_id"),
        "cable_table_rows",
        ["cable_table_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_cable_table_rows_organization_id"),
        "cable_table_rows",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "cable_runs",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("design_revision_id", sa.UUID(), nullable=False),
        sa.Column("lineage_id", sa.UUID(), nullable=False),
        sa.Column("tag", sa.String(length=60), nullable=False),
        sa.Column(
            "circuit_kind",
            sa.Enum(
                "dc_string",
                "dc_feeder",
                "bess_dc",
                "ac_inverter_output",
                "ac_feeder",
                "other",
                name="circuit_kind",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "phase",
            sa.Enum(
                "dc",
                "single_phase",
                "three_phase",
                name="circuit_phase",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("from_label", sa.String(length=200), nullable=False),
        sa.Column("to_label", sa.String(length=200), nullable=False),
        sa.Column("one_way_length_m", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("design_current_a", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("design_current_basis", sa.String(length=500), nullable=False),
        sa.Column("nominal_voltage_v", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("power_factor", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("cable_table_id", sa.UUID(), nullable=True),
        sa.Column("cable_table_row_id", sa.UUID(), nullable=True),
        sa.Column("derating_factors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("voltage_drop_limit_pct", sa.Numeric(precision=7, scale=4), nullable=True),
        sa.Column("voltage_drop_limit_source", sa.String(length=500), nullable=True),
        sa.Column("fault_current_a", sa.Numeric(precision=14, scale=3), nullable=True),
        sa.Column("clearing_time_s", sa.Numeric(precision=10, scale=5), nullable=True),
        sa.Column("k_value", sa.Numeric(precision=10, scale=3), nullable=True),
        sa.Column("k_source", sa.String(length=500), nullable=True),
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
            "design_current_a IS NULL OR design_current_a > 0",
            name=op.f("ck_cable_runs_current_pos"),
        ),
        sa.CheckConstraint(
            "k_value IS NULL OR k_source IS NOT NULL", name=op.f("ck_cable_runs_k_has_source")
        ),
        sa.CheckConstraint(
            "nominal_voltage_v IS NULL OR nominal_voltage_v > 0",
            name=op.f("ck_cable_runs_voltage_pos"),
        ),
        sa.CheckConstraint(
            "one_way_length_m IS NULL OR one_way_length_m > 0",
            name=op.f("ck_cable_runs_length_pos"),
        ),
        sa.CheckConstraint(
            "power_factor IS NULL OR (power_factor > 0 AND power_factor <= 1)",
            name=op.f("ck_cable_runs_pf_range"),
        ),
        sa.CheckConstraint(
            "voltage_drop_limit_pct IS NULL OR voltage_drop_limit_source IS NOT NULL",
            name=op.f("ck_cable_runs_vd_limit_has_source"),
        ),
        sa.ForeignKeyConstraint(
            ["cable_table_id"],
            ["cable_tables.id"],
            name=op.f("fk_cable_runs_cable_table_id_cable_tables"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cable_table_row_id"],
            ["cable_table_rows.id"],
            name=op.f("fk_cable_runs_cable_table_row_id_cable_table_rows"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_cable_runs_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["design_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_cable_runs_design_revision_id_design_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_cable_runs_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_cable_runs_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cable_runs")),
        sa.UniqueConstraint("design_revision_id", "tag", name="uq_cable_run_tag"),
    )
    op.create_index(
        op.f("ix_cable_runs_organization_id"), "cable_runs", ["organization_id"], unique=False
    )
    op.create_index("ix_cable_runs_revision", "cable_runs", ["design_revision_id"], unique=False)

    op.drop_constraint(op.f("ck_files_file_category"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_file_category"), "files", f"category IN ({_categories(NEW_CATEGORIES)})"
    )

    # Cable runs follow the same revision lock as other children (function from revision 0003).
    op.execute(
        """
        CREATE TRIGGER cable_runs_locked_revision
        BEFORE INSERT OR UPDATE OR DELETE ON cable_runs
        FOR EACH ROW EXECUTE FUNCTION design_block_locked_children();
        """
    )
    # A verified cable table is locked: only archiving (and the updated_at stamp) may change.
    op.execute(
        """
        CREATE FUNCTION cable_table_protect() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'cable tables cannot be deleted; archive them instead';
            END IF;
            IF OLD.verification_status = 'verified' AND (
                (to_jsonb(NEW) - 'archived_at' - 'updated_at')
                IS DISTINCT FROM (to_jsonb(OLD) - 'archived_at' - 'updated_at')
            ) THEN
                RAISE EXCEPTION 'cable table % is verified and locked', OLD.name;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER cable_tables_protected
        BEFORE UPDATE OR DELETE ON cable_tables
        FOR EACH ROW EXECUTE FUNCTION cable_table_protect();
        """
    )
    op.execute(
        """
        CREATE FUNCTION cable_table_rows_protect() RETURNS trigger AS $$
        DECLARE table_status text;
        BEGIN
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                SELECT verification_status INTO table_status FROM cable_tables
                 WHERE id = OLD.cable_table_id;
                IF table_status = 'verified' THEN
                    RAISE EXCEPTION 'cable table is verified and locked';
                END IF;
            END IF;
            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                SELECT verification_status INTO table_status FROM cable_tables
                 WHERE id = NEW.cable_table_id;
                IF table_status = 'verified' THEN
                    RAISE EXCEPTION 'cable table is verified and locked';
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER cable_table_rows_protected
        BEFORE INSERT OR UPDATE OR DELETE ON cable_table_rows
        FOR EACH ROW EXECUTE FUNCTION cable_table_rows_protect();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS cable_table_rows_protected ON cable_table_rows")
    op.execute("DROP FUNCTION IF EXISTS cable_table_rows_protect()")
    op.execute("DROP TRIGGER IF EXISTS cable_tables_protected ON cable_tables")
    op.execute("DROP FUNCTION IF EXISTS cable_table_protect()")
    op.execute("DROP TRIGGER IF EXISTS cable_runs_locked_revision ON cable_runs")
    op.drop_index("ix_cable_runs_revision", table_name="cable_runs")
    op.drop_index(op.f("ix_cable_runs_organization_id"), table_name="cable_runs")
    op.drop_table("cable_runs")
    op.drop_index(op.f("ix_cable_table_rows_organization_id"), table_name="cable_table_rows")
    op.drop_index(op.f("ix_cable_table_rows_cable_table_id"), table_name="cable_table_rows")
    op.drop_table("cable_table_rows")
    op.drop_index(op.f("ix_cable_tables_organization_id"), table_name="cable_tables")
    op.drop_table("cable_tables")
    op.execute("DELETE FROM files WHERE category = 'cable_table_source'")
    op.drop_constraint(op.f("ck_files_file_category"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_file_category"), "files", f"category IN ({_categories(OLD_CATEGORIES)})"
    )
