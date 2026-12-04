"""Sprint 2: clients, contacts, projects, authority profiles, deliverables, activity, files.

Revision ID: 5b2c9e1d7a40
Revises: 740316b0a4ee
Create Date: 2026-12-04 08:14:38.198545+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5b2c9e1d7a40"
down_revision: str | None = "740316b0a4ee"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("tax_reference", sa.String(length=60), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "archived",
                name="client_status",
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
            name=op.f("fk_clients_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_clients_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
    )
    op.create_index(
        op.f("ix_clients_organization_id"), "clients", ["organization_id"], unique=False
    )
    op.create_table(
        "client_contacts",
        sa.Column("client_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("designation", sa.String(length=120), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.Column(
            "notification_preferences", postgresql.JSONB(astext_type=sa.Text()), nullable=False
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
            ["client_id"],
            ["clients.id"],
            name=op.f("fk_client_contacts_client_id_clients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_client_contacts_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_client_contacts_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_client_contacts")),
    )
    op.create_index(
        op.f("ix_client_contacts_client_id"), "client_contacts", ["client_id"], unique=False
    )
    op.create_index(
        op.f("ix_client_contacts_organization_id"),
        "client_contacts",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "projects",
        sa.Column("client_id", sa.UUID(), nullable=True),
        sa.Column("project_number", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "project_type",
            sa.Enum(
                "rooftop_pv",
                "ground_mount_pv",
                "pv_bess",
                "bess_only",
                "other",
                name="project_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "country_code",
            sa.Enum("IN", "US", name="project_country", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        sa.Column("pm_surya_ghar_scheme", sa.Boolean(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "unit_system",
            sa.Enum(
                "metric",
                "imperial",
                name="project_unit_system",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("city_county", sa.String(length=120), nullable=True),
        sa.Column("district", sa.String(length=120), nullable=True),
        sa.Column("state_region", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=20), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("utility_or_discom", sa.String(length=200), nullable=True),
        sa.Column("ahj_name", sa.String(length=200), nullable=True),
        sa.Column(
            "grid_connection",
            sa.Enum(
                "not_specified",
                "grid_connected",
                "off_grid",
                "hybrid",
                name="grid_connection",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("service_voltage_v", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column(
            "service_phase",
            sa.Enum(
                "not_specified",
                "single_phase",
                "split_phase",
                "three_phase",
                name="service_phase",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("frequency_hz", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("target_dc_capacity_w", sa.Numeric(precision=16, scale=3), nullable=True),
        sa.Column("target_ac_capacity_w", sa.Numeric(precision=16, scale=3), nullable=True),
        sa.Column("existing_service_notes", sa.Text(), nullable=True),
        sa.Column("equipment_intake", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "lead",
                "intake",
                "data_incomplete",
                "ready_for_engineering",
                "engineering_in_progress",
                "internal_qa",
                "client_review",
                "revision_required",
                "approved_for_issue",
                "delivered",
                "closed",
                "on_hold",
                "cancelled",
                "authority_comments_received",
                "resubmission",
                "awaiting_client",
                "awaiting_utility",
                name="project_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum(
                "low",
                "normal",
                "high",
                "urgent",
                name="project_priority",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("project_manager_id", sa.UUID(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("permit_submission_date", sa.Date(), nullable=True),
        sa.Column("wizard_step", sa.Integer(), nullable=False),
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
            "pm_surya_ghar_scheme = false OR country_code = 'IN'",
            name=op.f("ck_projects_scheme_india_only"),
        ),
        sa.CheckConstraint(
            "latitude IS NULL OR latitude BETWEEN -90 AND 90", name=op.f("ck_projects_latitude")
        ),
        sa.CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
            name=op.f("ck_projects_longitude"),
        ),
        sa.CheckConstraint("wizard_step BETWEEN 1 AND 6", name=op.f("ck_projects_wizard_step")),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["clients.id"],
            name=op.f("fk_projects_client_id_clients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_projects_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_projects_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_manager_id"],
            ["users.id"],
            name=op.f("fk_projects_project_manager_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("organization_id", "project_number", name="uq_projects_org_number"),
    )
    op.create_index(op.f("ix_projects_client_id"), "projects", ["client_id"], unique=False)
    op.create_index(
        "ix_projects_org_status", "projects", ["organization_id", "status"], unique=False
    )
    op.create_index(
        op.f("ix_projects_organization_id"), "projects", ["organization_id"], unique=False
    )
    op.create_table(
        "files",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("storage_key", sa.String(length=300), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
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
                name="file_category",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("supersedes_file_id", sa.UUID(), nullable=True),
        sa.Column("superseded_by_file_id", sa.UUID(), nullable=True),
        sa.Column(
            "malware_scan_status",
            sa.Enum(
                "not_scanned",
                "clean",
                "infected",
                "failed",
                name="malware_scan_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "retention_status",
            sa.Enum(
                "active",
                "legal_hold",
                "pending_deletion",
                name="retention_status",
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
            name=op.f("fk_files_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_files_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_files_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_file_id"],
            ["files.id"],
            name=op.f("fk_files_superseded_by_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_file_id"],
            ["files.id"],
            name=op.f("fk_files_supersedes_file_id_files"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_files_storage_key")),
    )
    op.create_index(op.f("ix_files_organization_id"), "files", ["organization_id"], unique=False)
    op.create_index("ix_files_project_created", "files", ["project_id", "created_at"], unique=False)
    op.create_index(op.f("ix_files_sha256"), "files", ["sha256"], unique=False)
    op.create_table(
        "project_activity_events",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_project_activity_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_activity_events_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_activity_events_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_activity_events")),
    )
    op.create_index(
        op.f("ix_project_activity_events_organization_id"),
        "project_activity_events",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_activity_project_created",
        "project_activity_events",
        ["project_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "project_authority_profiles",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column(
            "country_code",
            sa.Enum(
                "IN", "US", name="authority_country", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("profile_id", sa.UUID(), nullable=True),
        sa.Column("profile_version", sa.String(length=40), nullable=True),
        sa.Column(
            "verified_status",
            sa.Enum(
                "unverified",
                "verified",
                "expired",
                name="verified_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("verified_by", sa.UUID(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unverified_acknowledged_by", sa.UUID(), nullable=True),
        sa.Column("unverified_acknowledged_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_project_authority_profiles_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_authority_profiles_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_authority_profiles_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["unverified_acknowledged_by"],
            ["users.id"],
            name=op.f("fk_project_authority_profiles_unverified_acknowledged_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_project_authority_profiles_verified_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_authority_profiles")),
        sa.UniqueConstraint("project_id", name=op.f("uq_project_authority_profiles_project_id")),
    )
    op.create_index(
        op.f("ix_project_authority_profiles_organization_id"),
        "project_authority_profiles",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "project_deliverables",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column(
            "deliverable_type",
            sa.Enum(
                "sld",
                "cable_schedule",
                "calculation_report",
                "boq",
                "permit_package",
                "interconnection_documents",
                "as_built",
                "other",
                name="deliverable_type",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column(
            "format",
            sa.Enum(
                "pdf",
                "dwg",
                "dxf",
                "xlsx",
                "docx",
                "other",
                name="deliverable_format",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "review_level",
            sa.Enum(
                "internal_check",
                "independent_check",
                "approving_engineer",
                name="review_level",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "planned",
                "in_progress",
                "issued",
                "not_required",
                name="deliverable_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("issued_document_id", sa.UUID(), nullable=True),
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
            name=op.f("fk_project_deliverables_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_project_deliverables_organization_id_organizations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_deliverables_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project_deliverables")),
    )
    op.create_index(
        op.f("ix_project_deliverables_organization_id"),
        "project_deliverables",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_project_deliverables_project_id"),
        "project_deliverables",
        ["project_id"],
        unique=False,
    )

    op.create_index(
        "uq_client_contacts_one_primary",
        "client_contacts",
        ["client_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )
    op.create_index(
        "uq_files_supersedes_file_id",
        "files",
        ["supersedes_file_id"],
        unique=True,
        postgresql_where=sa.text("supersedes_file_id IS NOT NULL"),
    )

    # The project timeline is append-only: block UPDATE and DELETE at the database level.
    op.execute(
        """
        CREATE FUNCTION project_activity_block_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'project_activity_events is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER project_activity_append_only
        BEFORE UPDATE OR DELETE ON project_activity_events
        FOR EACH ROW EXECUTE FUNCTION project_activity_block_change();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS project_activity_append_only ON project_activity_events")
    op.execute("DROP FUNCTION IF EXISTS project_activity_block_change()")
    op.drop_index("uq_files_supersedes_file_id", table_name="files", if_exists=True)
    op.drop_index("uq_client_contacts_one_primary", table_name="client_contacts", if_exists=True)
    op.drop_index(op.f("ix_project_deliverables_project_id"), table_name="project_deliverables")
    op.drop_index(
        op.f("ix_project_deliverables_organization_id"), table_name="project_deliverables"
    )
    op.drop_table("project_deliverables")
    op.drop_index(
        op.f("ix_project_authority_profiles_organization_id"),
        table_name="project_authority_profiles",
    )
    op.drop_table("project_authority_profiles")
    op.drop_index("ix_project_activity_project_created", table_name="project_activity_events")
    op.drop_index(
        op.f("ix_project_activity_events_organization_id"), table_name="project_activity_events"
    )
    op.drop_table("project_activity_events")
    op.drop_index(op.f("ix_files_sha256"), table_name="files")
    op.drop_index("ix_files_project_created", table_name="files")
    op.drop_index(op.f("ix_files_organization_id"), table_name="files")
    op.drop_table("files")
    op.drop_index(op.f("ix_projects_organization_id"), table_name="projects")
    op.drop_index("ix_projects_org_status", table_name="projects")
    op.drop_index(op.f("ix_projects_client_id"), table_name="projects")
    op.drop_table("projects")
    op.drop_index(op.f("ix_client_contacts_organization_id"), table_name="client_contacts")
    op.drop_index(op.f("ix_client_contacts_client_id"), table_name="client_contacts")
    op.drop_table("client_contacts")
    op.drop_index(op.f("ix_clients_organization_id"), table_name="clients")
    op.drop_table("clients")
