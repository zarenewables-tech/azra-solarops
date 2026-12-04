"""Sprint 3: equipment catalogue, certifications, design revisions, snapshots, PV configuration.

Revision ID: 8d41c7e2f9a3
Revises: 5b2c9e1d7a40
Create Date: 2026-12-04 08:56:31.914788+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8d41c7e2f9a3"
down_revision: str | None = "5b2c9e1d7a40"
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
    "other",
)
NEW_CATEGORIES = (*OLD_CATEGORIES[:-1], "certificate_evidence", "other")


def _categories(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.create_table(
        "equipment_manufacturers",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("website", sa.String(length=300), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "archived",
                name="manufacturer_status",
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
            name=op.f("fk_equipment_manufacturers_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_equipment_manufacturers_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equipment_manufacturers")),
        sa.UniqueConstraint("organization_id", "name", name="uq_manufacturer_org_name"),
    )
    op.create_index(
        op.f("ix_equipment_manufacturers_organization_id"),
        "equipment_manufacturers",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "design_revisions",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("revision_code", sa.String(length=20), nullable=False),
        sa.Column("revision_reason", sa.String(length=500), nullable=False),
        sa.Column(
            "change_source",
            sa.Enum(
                "initial",
                "client",
                "ahj",
                "utility",
                "engineer",
                "equipment_substitution",
                "site_change",
                name="change_source",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "in_review",
                "approved",
                "issued",
                "superseded",
                name="revision_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("supersedes_revision_id", sa.UUID(), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.UUID(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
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
            ["approved_by"],
            ["users.id"],
            name=op.f("fk_design_revisions_approved_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_design_revisions_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_design_revisions_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_design_revisions_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_design_revisions_supersedes_revision_id_design_revisions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_revisions")),
        sa.UniqueConstraint("project_id", "revision_number", name="uq_design_revision_number"),
    )
    op.create_index(
        op.f("ix_design_revisions_organization_id"),
        "design_revisions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_design_revisions_project_id"), "design_revisions", ["project_id"], unique=False
    )
    op.create_index(
        "uq_design_revisions_one_draft",
        "design_revisions",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )
    op.create_table(
        "equipment_models",
        sa.Column("manufacturer_id", sa.UUID(), nullable=False),
        sa.Column(
            "equipment_type",
            sa.Enum(
                "module",
                "inverter",
                "battery",
                "pcs",
                "cable",
                "protection",
                "switchgear",
                "mounting",
                "transformer",
                "other",
                name="equipment_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("model_number", sa.String(length=200), nullable=False),
        sa.Column("datasheet_revision", sa.String(length=80), nullable=False),
        sa.Column("datasheet_file_id", sa.UUID(), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("specifications", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "verification_status",
            sa.Enum(
                "unverified",
                "verified",
                "rejected",
                name="equipment_verification",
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
            name=op.f("fk_equipment_models_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["datasheet_file_id"],
            ["files.id"],
            name=op.f("fk_equipment_models_datasheet_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["manufacturer_id"],
            ["equipment_manufacturers.id"],
            name=op.f("fk_equipment_models_manufacturer_id_equipment_manufacturers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_equipment_models_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_equipment_models_verified_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equipment_models")),
        sa.UniqueConstraint(
            "organization_id",
            "manufacturer_id",
            "equipment_type",
            "model_number",
            "datasheet_revision",
            name="uq_equipment_model_identity",
        ),
    )
    op.create_index(
        "ix_equipment_models_org_type",
        "equipment_models",
        ["organization_id", "equipment_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_equipment_models_organization_id"),
        "equipment_models",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "pv_system_configurations",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("design_revision_id", sa.UUID(), nullable=False),
        sa.Column("target_dc_capacity_w", sa.Numeric(precision=16, scale=3), nullable=True),
        sa.Column("target_ac_capacity_w", sa.Numeric(precision=16, scale=3), nullable=True),
        sa.Column(
            "phase_type",
            sa.Enum(
                "not_specified",
                "single_phase",
                "split_phase",
                "three_phase",
                name="pv_config_phase",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("ac_voltage_v", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("frequency_hz", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("design_min_cell_temp_c", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column("design_max_cell_temp_c", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column("temperature_source", sa.String(length=500), nullable=True),
        sa.Column("design_basis", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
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
            name=op.f("fk_pv_system_configurations_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["design_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_pv_system_configurations_design_revision_id_design_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_pv_system_configurations_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_pv_system_configurations_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pv_system_configurations")),
        sa.UniqueConstraint(
            "design_revision_id", name=op.f("uq_pv_system_configurations_design_revision_id")
        ),
    )
    op.create_index(
        op.f("ix_pv_system_configurations_organization_id"),
        "pv_system_configurations",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "equipment_certifications",
        sa.Column("equipment_model_id", sa.UUID(), nullable=False),
        sa.Column("scheme_or_standard", sa.String(length=200), nullable=False),
        sa.Column("certificate_number", sa.String(length=120), nullable=True),
        sa.Column("issuer", sa.String(length=200), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=True),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("evidence_file_id", sa.UUID(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "unverified",
                "verified",
                "rejected",
                name="certification_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_equipment_certifications_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_model_id"],
            ["equipment_models.id"],
            name=op.f("fk_equipment_certifications_equipment_model_id_equipment_models"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id"],
            ["files.id"],
            name=op.f("fk_equipment_certifications_evidence_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_equipment_certifications_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_equipment_certifications_reviewed_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equipment_certifications")),
    )
    op.create_index(
        op.f("ix_equipment_certifications_equipment_model_id"),
        "equipment_certifications",
        ["equipment_model_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_equipment_certifications_organization_id"),
        "equipment_certifications",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "project_equipment_snapshots",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("design_revision_id", sa.UUID(), nullable=False),
        sa.Column("equipment_model_id", sa.UUID(), nullable=True),
        sa.Column("lineage_id", sa.UUID(), nullable=False),
        sa.Column(
            "equipment_type",
            sa.Enum(
                "module",
                "inverter",
                "battery",
                "pcs",
                "cable",
                "protection",
                "switchgear",
                "mounting",
                "transformer",
                "other",
                name="snapshot_equipment_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("manufacturer_snapshot", sa.String(length=200), nullable=False),
        sa.Column("model_snapshot", sa.String(length=200), nullable=False),
        sa.Column("datasheet_revision_snapshot", sa.String(length=80), nullable=False),
        sa.Column(
            "specifications_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("datasheet_file_id", sa.UUID(), nullable=True),
        sa.Column(
            "source_type",
            sa.Enum(
                "catalogue",
                "customer_supplied",
                "manual_entry",
                name="equipment_source",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "verified_status",
            sa.Enum(
                "unverified",
                "verified",
                "rejected",
                name="snapshot_verification",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("quantity", sa.Integer(), nullable=True),
        sa.Column("tag", sa.String(length=60), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_project_equipment_snapshots_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["datasheet_file_id"],
            ["files.id"],
            name=op.f("fk_project_equipment_snapshots_datasheet_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["design_revision_id"],
            ["design_revisions.id"],
            name=op.f("fk_project_equipment_snapshots_design_revision_id_design_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_model_id"],
            ["equipment_models.id"],
            name=op.f("fk_project_equipment_snapshots_equipment_model_id_equipment_models"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_equipment_snapshots_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_equipment_snapshots_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_equipment_snapshots")),
    )
    op.create_index(
        "ix_equipment_snapshots_revision",
        "project_equipment_snapshots",
        ["design_revision_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_project_equipment_snapshots_organization_id"),
        "project_equipment_snapshots",
        ["organization_id"],
        unique=False,
    )
    op.alter_column("files", "project_id", existing_type=sa.UUID(), nullable=True)

    # Organisation-level files (catalogue datasheets, certificate evidence) need a new category.
    op.drop_constraint(op.f("ck_files_file_category"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_file_category"),
        "files",
        f"category IN ({_categories(NEW_CATEGORIES)})",
    )

    # Locked (non-draft) revisions are read-only, also at the database level.
    op.execute(
        """
        CREATE FUNCTION design_block_locked_children() RETURNS trigger AS $$
        DECLARE rev_status text;
        BEGIN
            -- The row's current revision (UPDATE/DELETE) and its destination (INSERT/UPDATE)
            -- must both be drafts, so a row can never be moved out of a locked revision.
            IF TG_OP IN ('UPDATE', 'DELETE') THEN
                SELECT status INTO rev_status FROM design_revisions
                 WHERE id = OLD.design_revision_id;
                IF rev_status IS DISTINCT FROM 'draft' THEN
                    RAISE EXCEPTION 'design revision is locked (status %)', rev_status;
                END IF;
            END IF;
            IF TG_OP IN ('INSERT', 'UPDATE') THEN
                SELECT status INTO rev_status FROM design_revisions
                 WHERE id = NEW.design_revision_id;
                IF rev_status IS DISTINCT FROM 'draft' THEN
                    RAISE EXCEPTION 'design revision is locked (status %)', rev_status;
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
    for table in ("project_equipment_snapshots", "pv_system_configurations"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_locked_revision
            BEFORE INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION design_block_locked_children();
            """
        )
    op.execute(
        """
        CREATE FUNCTION design_revisions_protect() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'design revisions cannot be deleted';
            END IF;
            IF OLD.status IN ('superseded', 'issued') THEN
                RAISE EXCEPTION 'design revision % is locked (status %)',
                    OLD.revision_code, OLD.status;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER design_revisions_protected
        BEFORE UPDATE OR DELETE ON design_revisions
        FOR EACH ROW EXECUTE FUNCTION design_revisions_protect();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS design_revisions_protected ON design_revisions")
    op.execute("DROP FUNCTION IF EXISTS design_revisions_protect()")
    for table in ("project_equipment_snapshots", "pv_system_configurations"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_locked_revision ON {table}")
    op.execute("DROP FUNCTION IF EXISTS design_block_locked_children()")
    op.drop_index(
        op.f("ix_project_equipment_snapshots_organization_id"),
        table_name="project_equipment_snapshots",
    )
    op.drop_index("ix_equipment_snapshots_revision", table_name="project_equipment_snapshots")
    op.drop_table("project_equipment_snapshots")
    op.drop_index(
        op.f("ix_equipment_certifications_organization_id"), table_name="equipment_certifications"
    )
    op.drop_index(
        op.f("ix_equipment_certifications_equipment_model_id"),
        table_name="equipment_certifications",
    )
    op.drop_table("equipment_certifications")
    op.drop_index(
        op.f("ix_pv_system_configurations_organization_id"), table_name="pv_system_configurations"
    )
    op.drop_table("pv_system_configurations")
    op.drop_index(op.f("ix_equipment_models_organization_id"), table_name="equipment_models")
    op.drop_index("ix_equipment_models_org_type", table_name="equipment_models")
    op.drop_table("equipment_models")
    op.drop_index(
        "uq_design_revisions_one_draft",
        table_name="design_revisions",
        postgresql_where=sa.text("status = 'draft'"),
    )
    op.drop_index(op.f("ix_design_revisions_project_id"), table_name="design_revisions")
    op.drop_index(op.f("ix_design_revisions_organization_id"), table_name="design_revisions")
    op.drop_table("design_revisions")
    op.drop_index(
        op.f("ix_equipment_manufacturers_organization_id"), table_name="equipment_manufacturers"
    )
    op.drop_table("equipment_manufacturers")
    # Organisation-level file rows cannot survive the downgrade (their bytes stay in storage).
    op.execute("DELETE FROM files WHERE project_id IS NULL")
    op.drop_constraint(op.f("ck_files_file_category"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_file_category"), "files", f"category IN ({_categories(OLD_CATEGORIES)})"
    )
    op.alter_column("files", "project_id", existing_type=sa.UUID(), nullable=False)
