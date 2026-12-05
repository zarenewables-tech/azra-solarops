"""Sprint 6: standards source register, versioned rule packs and project rule-pack selection.

Revision ID: 8d4f1a6c2b37
Revises: 7c2e5d9a4b16
Create Date: 2026-12-05 02:08:02.941460+00:00
"""

import uuid
from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8d4f1a6c2b37"
down_revision: str | None = "7c2e5d9a4b16"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The blueprint's Part O source register (checked 03 Dec 2026), as metadata only. Every row
# starts "registered": a platform admin must confirm the edition, amendments and access before
# any rule can cite it. Nothing here is a rule value.
ACCESS_DATE = "2026-12-03"
_CHECK = "Confirm the current edition, amendments and applicability before citing it in a rule."
SEED_SOURCES: list[dict[str, str]] = [
    {
        "region": "IN",
        "publisher": "Central Electricity Authority (CEA)",
        "document_title": "Measures Relating to Safety and Electric Supply Regulations",
        "document_id": "CEA Safety and Electric Supply Regulations",
        "edition": "2023",
        "amendment": "2026 Amendment listed in the CEA regulations catalogue",
        "source_url": "https://www.cea.nic.in/regulations-subcategory/"
        "526382c1-1609-46dd-8ec0-24aac98caae0?lang=en",
        "notes": _CHECK,
    },
    {
        "region": "IN",
        "publisher": "Central Electricity Authority (CEA)",
        "document_title": "Technical Standards for Connectivity of the Distributed Generation"
        " Resources",
        "document_id": "CEA DG Connectivity Technical Standards",
        "edition": "2013",
        "amendment": "2019 amendment listed by CEA",
        "source_url": "https://cea.nic.in/regulations-subcategory/"
        "bfbde7c6-6263-4966-9fe0-14af26aa9cfb?lang=en",
        "notes": _CHECK,
    },
    {
        "region": "IN",
        "publisher": "Bureau of Indian Standards (BIS)",
        "document_title": "Products under compulsory registration (Scheme-II): PV modules,"
        " inverters and related standards and notifications",
        "document_id": "BIS CRS Scheme-II list",
        "edition": "",
        "amendment": "",
        "source_url": "https://www.bis.gov.in/product-certification/"
        "products-under-compulsory-certification/scheme-ii-registration-scheme/",
        "notes": "Product certification list. Check the exact product category and order for"
        " each equipment model; it is not a design rule source.",
    },
    {
        "region": "IN",
        "publisher": "Bureau of Indian Standards (BIS)",
        "document_title": "BIS standards portal (identifier, edition, reaffirmation and"
        " amendment lookup)",
        "document_id": "BIS standards portal",
        "edition": "",
        "amendment": "",
        "source_url": "https://standards.bis.gov.in/",
        "notes": "A lookup portal for verifying BIS standards, not a rule source itself.",
    },
    {
        "region": "IN",
        "publisher": "Ministry of New and Renewable Energy (MNRE)",
        "document_title": "Grid Connected Rooftop Solar Programme / PM-Surya Ghar documents",
        "document_id": "MNRE Rooftop Solar / PM-Surya Ghar documents",
        "edition": "",
        "amendment": "",
        "source_url": "https://mnre.gov.in/offerings/schemes-and-services/details/"
        "grid-connected-rooftop-solar-programme-QTO1IjMtQWa",
        "notes": "Applies only to projects within the residential-consumer scheme component;"
        " never to C&I projects by default.",
    },
    {
        "region": "IN",
        "publisher": "Ministry of New and Renewable Energy (MNRE)",
        "document_title": "PM-Surya Ghar technical specifications",
        "document_id": "MNRE PM-Surya Ghar technical specifications",
        "edition": "Document published July 2025 (per the MNRE upload path)",
        "amendment": "",
        "source_url": "https://mnre.gov.in/static/uploads/2025/07/"
        "5307df6a2e5fa7bdf8a5efa80a5ab29c.pdf",
        "notes": "Scheme projects only. Confirm this is the latest applicable document.",
    },
    {
        "region": "US",
        "publisher": "National Fire Protection Association (NFPA)",
        "document_title": "NFPA 70, National Electrical Code",
        "document_id": "NFPA 70",
        "edition": "2026 (latest published edition)",
        "amendment": "",
        "source_url": "https://www.nfpa.org/codes-and-standards/"
        "nfpa-70-standard-for-electrical-wiring/70",
        "notes": "Published edition is not the adopted edition. A project uses the edition its"
        " jurisdiction adopted for the permit date; register that edition separately.",
    },
    {
        "region": "US",
        "publisher": "National Fire Protection Association (NFPA)",
        "document_title": "NEC enforcement maps (state adoption editions)",
        "document_id": "NFPA NEC enforcement maps",
        "edition": "",
        "amendment": "",
        "source_url": "https://www.nfpa.org/education-and-research/electrical/nec-enforcement-maps",
        "notes": "Adoption changes over time: recheck for every project. Not a rule source.",
    },
    {
        "region": "INTL",
        "publisher": "IEEE",
        "document_title": "IEEE 1547, Interconnection and Interoperability of Distributed"
        " Energy Resources with Associated Electric Power Systems Interfaces",
        "document_id": "IEEE 1547",
        "edition": "2018",
        "amendment": "Check for amendments",
        "source_url": "https://standards.ieee.org/ieee/1547/5915/",
        "notes": "Utility-specific technical requirements still apply.",
    },
    {
        "region": "US",
        "publisher": "National Fire Protection Association (NFPA)",
        "document_title": "NFPA 855, Standard for the Installation of Stationary Energy Storage"
        " Systems",
        "document_id": "NFPA 855",
        "edition": "2026 (latest published edition)",
        "amendment": "",
        "source_url": "https://www.nfpa.org/codes-and-standards/nfpa/855",
        "notes": "Do not assume an AHJ has adopted the latest edition.",
    },
]
_COPYRIGHT = (
    "Metadata and link only. Standards may be copyrighted: store licensed references and"
    " approved rule parameters, never the text of the standard."
)

PACK_PROTECT = """
CREATE FUNCTION rule_pack_protect() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'draft' THEN
            RAISE EXCEPTION 'rule pack % v% is % and cannot be deleted',
                OLD.pack_key, OLD.version, OLD.status;
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.status IN ('published', 'retired') THEN
        IF NOT (OLD.status = 'published' AND NEW.status = 'retired' AND
            (to_jsonb(NEW) - 'status' - 'retired_by' - 'retired_at' - 'updated_at') =
            (to_jsonb(OLD) - 'status' - 'retired_by' - 'retired_at' - 'updated_at')) THEN
            RAISE EXCEPTION 'rule pack % v% is % and locked; create a new version',
                OLD.pack_key, OLD.version, OLD.status;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

RULES_PROTECT = """
CREATE FUNCTION rule_pack_rules_protect() RETURNS trigger AS $$
DECLARE pack_status text;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        SELECT status INTO pack_status FROM rule_packs WHERE id = OLD.rule_pack_id;
        IF pack_status IS NOT NULL AND pack_status <> 'draft' THEN
            RAISE EXCEPTION 'rules can change only while their rule pack is a draft';
        END IF;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        SELECT status INTO pack_status FROM rule_packs WHERE id = NEW.rule_pack_id;
        IF pack_status <> 'draft' THEN
            RAISE EXCEPTION 'rules can change only while their rule pack is a draft';
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "rule_packs",
        sa.Column("pack_key", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=30), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("scope", sa.String(length=200), nullable=False),
        sa.Column(
            "jurisdiction_level",
            sa.Enum(
                "national",
                "state",
                "utility",
                "local",
                name="jurisdiction_level",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("jurisdiction_key", sa.String(length=120), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "in_review",
                "published",
                "retired",
                name="rule_pack_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("previous_version_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("submitted_by", sa.UUID(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.UUID(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=False),
        sa.Column("retired_by", sa.UUID(), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column("test_report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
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
            "country_code IN ('IN', 'US')", name=op.f("ck_rule_packs_country_code_known")
        ),
        sa.CheckConstraint(
            "status NOT IN ('published', 'retired') OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND submitted_by IS NOT NULL AND approved_by <> submitted_by AND content IS NOT NULL AND content_sha256 IS NOT NULL AND effective_from IS NOT NULL)",
            name=op.f("ck_rule_packs_published_is_approved"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL OR effective_to > effective_from",
            name=op.f("ck_rule_packs_effective_range"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"],
            ["users.id"],
            name=op.f("fk_rule_packs_approved_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_rule_packs_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["previous_version_id"],
            ["rule_packs.id"],
            name=op.f("fk_rule_packs_previous_version_id_rule_packs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["retired_by"],
            ["users.id"],
            name=op.f("fk_rule_packs_retired_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by"],
            ["users.id"],
            name=op.f("fk_rule_packs_submitted_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_packs")),
        sa.UniqueConstraint("pack_key", "version", name="uq_rule_pack_version"),
    )
    op.create_index(
        "ix_rule_packs_country_status", "rule_packs", ["country_code", "status"], unique=False
    )
    op.create_table(
        "standards_sources",
        sa.Column(
            "region",
            sa.Enum(
                "IN", "US", "INTL", name="source_region", native_enum=False, create_constraint=True
            ),
            nullable=False,
        ),
        sa.Column("publisher", sa.String(length=200), nullable=False),
        sa.Column("document_title", sa.String(length=500), nullable=False),
        sa.Column("document_id", sa.String(length=200), nullable=False),
        sa.Column("edition", sa.String(length=200), nullable=False),
        sa.Column("amendment", sa.String(length=300), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("access_date", sa.Date(), nullable=True),
        sa.Column("copyright_access_notes", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "registered",
                "verified",
                "superseded",
                name="source_status",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("verified_by", sa.UUID(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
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
            "status <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name=op.f("ck_standards_sources_verified_has_reviewer"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_standards_sources_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["verified_by"],
            ["users.id"],
            name=op.f("fk_standards_sources_verified_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_standards_sources")),
        sa.UniqueConstraint("publisher", "document_id", "edition", name="uq_standards_source"),
    )
    op.create_table(
        "rule_pack_rules",
        sa.Column("rule_pack_id", sa.UUID(), nullable=False),
        sa.Column("rule_key", sa.String(length=80), nullable=False),
        sa.Column("rule_description", sa.Text(), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=True),
        sa.Column("source_clause_reference", sa.String(length=300), nullable=False),
        sa.Column("test_cases", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("test_case_reference", sa.String(length=500), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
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
            name=op.f("fk_rule_pack_rules_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rule_pack_id"],
            ["rule_packs.id"],
            name=op.f("fk_rule_pack_rules_rule_pack_id_rule_packs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["standards_sources.id"],
            name=op.f("fk_rule_pack_rules_source_id_standards_sources"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_pack_rules")),
    )
    op.create_index("ix_rule_pack_rules_pack", "rule_pack_rules", ["rule_pack_id"], unique=False)
    op.add_column("project_authority_profiles", sa.Column("rule_pack_id", sa.UUID(), nullable=True))
    op.add_column(
        "project_authority_profiles", sa.Column("rule_pack_selected_by", sa.UUID(), nullable=True)
    )
    op.add_column(
        "project_authority_profiles",
        sa.Column("rule_pack_selected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        op.f("fk_project_authority_profiles_rule_pack_id_rule_packs"),
        "project_authority_profiles",
        "rule_packs",
        ["rule_pack_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_project_authority_profiles_rule_pack_selected_by_users"),
        "project_authority_profiles",
        "users",
        ["rule_pack_selected_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    # ### end Alembic commands ###
    op.execute(PACK_PROTECT)
    op.execute(
        "CREATE TRIGGER rule_packs_protected BEFORE UPDATE OR DELETE ON rule_packs"
        " FOR EACH ROW EXECUTE FUNCTION rule_pack_protect()"
    )
    op.execute(RULES_PROTECT)
    op.execute(
        "CREATE TRIGGER rule_pack_rules_protected BEFORE INSERT OR UPDATE OR DELETE"
        " ON rule_pack_rules FOR EACH ROW EXECUTE FUNCTION rule_pack_rules_protect()"
    )
    sources = sa.table(
        "standards_sources",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("region", sa.String),
        sa.column("publisher", sa.String),
        sa.column("document_title", sa.String),
        sa.column("document_id", sa.String),
        sa.column("edition", sa.String),
        sa.column("amendment", sa.String),
        sa.column("source_url", sa.String),
        sa.column("access_date", sa.Date),
        sa.column("copyright_access_notes", sa.Text),
        sa.column("notes", sa.Text),
        sa.column("status", sa.String),
        sa.column("verification_note", sa.Text),
    )
    op.bulk_insert(
        sources,
        [
            {
                "id": uuid.uuid4(),
                **row,
                "access_date": date.fromisoformat(ACCESS_DATE),
                "copyright_access_notes": _COPYRIGHT,
                "status": "registered",
                "verification_note": "",
            }
            for row in SEED_SOURCES
        ],
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS rule_pack_rules_protected ON rule_pack_rules")
    op.execute("DROP FUNCTION IF EXISTS rule_pack_rules_protect()")
    op.execute("DROP TRIGGER IF EXISTS rule_packs_protected ON rule_packs")
    op.execute("DROP FUNCTION IF EXISTS rule_pack_protect()")
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_constraint(
        op.f("fk_project_authority_profiles_rule_pack_selected_by_users"),
        "project_authority_profiles",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_project_authority_profiles_rule_pack_id_rule_packs"),
        "project_authority_profiles",
        type_="foreignkey",
    )
    op.drop_column("project_authority_profiles", "rule_pack_selected_at")
    op.drop_column("project_authority_profiles", "rule_pack_selected_by")
    op.drop_column("project_authority_profiles", "rule_pack_id")
    op.drop_index("ix_rule_pack_rules_pack", table_name="rule_pack_rules")
    op.drop_table("rule_pack_rules")
    op.drop_table("standards_sources")
    op.drop_index("ix_rule_packs_country_status", table_name="rule_packs")
    op.drop_table("rule_packs")
    # ### end Alembic commands ###
