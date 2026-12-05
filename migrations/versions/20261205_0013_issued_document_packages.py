"""Issued document packages (Sprint 8 part 3, ADR 0014).

An approving engineer issues an approved revision: its approved draft package is re-rendered as
a new ``issue`` package that names the recorded sign-offs. The revision becomes ``issued`` (the
existing revision trigger already locks issued revisions). Issued packages and their documents
are protected by the existing package triggers; this migration adds the columns, their
consistency check and the one-issue-per-revision index.

Revision ID: 4f7a2c9e1b63
Revises: 9c1e4b7d2a58
Create Date: 2026-12-05 09:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4f7a2c9e1b63"
down_revision: str | None = "9c1e4b7d2a58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ISSUE_FIELDS = (
    "(package_kind = 'draft' AND source_package_id IS NULL AND approval_signoff_id IS NULL"
    " AND issue_purpose IS NULL AND issued_by IS NULL)"
    " OR (package_kind = 'issue' AND source_package_id IS NOT NULL"
    " AND approval_signoff_id IS NOT NULL AND issue_purpose IN ('A', 'B', 'C', 'D')"
    " AND issued_by IS NOT NULL)"
)

# Same rules as before, plus: the issue columns never change once written.
PROTECT = """
CREATE OR REPLACE FUNCTION document_package_protect() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'document packages are never deleted';
  END IF;
  IF OLD.status <> 'generating' THEN
    RAISE EXCEPTION 'document package % is % and can no longer change', OLD.id, OLD.status;
  END IF;
  IF NEW.input_snapshot IS DISTINCT FROM OLD.input_snapshot
     OR NEW.input_sha256 IS DISTINCT FROM OLD.input_sha256
     OR NEW.package_number IS DISTINCT FROM OLD.package_number
     OR NEW.design_revision_id IS DISTINCT FROM OLD.design_revision_id
     OR NEW.package_kind IS DISTINCT FROM OLD.package_kind
     OR NEW.source_package_id IS DISTINCT FROM OLD.source_package_id
     OR NEW.approval_signoff_id IS DISTINCT FROM OLD.approval_signoff_id
     OR NEW.issue_purpose IS DISTINCT FROM OLD.issue_purpose
     OR NEW.issued_by IS DISTINCT FROM OLD.issued_by THEN
    RAISE EXCEPTION 'a document package snapshot is immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

OLD_PROTECT = """
CREATE OR REPLACE FUNCTION document_package_protect() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'document packages are never deleted';
  END IF;
  IF OLD.status <> 'generating' THEN
    RAISE EXCEPTION 'document package % is % and can no longer change', OLD.id, OLD.status;
  END IF;
  IF NEW.input_snapshot IS DISTINCT FROM OLD.input_snapshot
     OR NEW.input_sha256 IS DISTINCT FROM OLD.input_sha256
     OR NEW.package_number IS DISTINCT FROM OLD.package_number
     OR NEW.design_revision_id IS DISTINCT FROM OLD.design_revision_id THEN
    RAISE EXCEPTION 'a document package snapshot is immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.add_column(
        "document_packages",
        sa.Column(
            "package_kind",
            sa.Enum(
                "draft",
                "issue",
                name="package_kind",
                native_enum=False,
                create_constraint=True,
                length=40,
            ),
            nullable=False,
            server_default="draft",
        ),
    )
    op.alter_column("document_packages", "package_kind", server_default=None)
    op.add_column("document_packages", sa.Column("source_package_id", sa.UUID(), nullable=True))
    op.add_column("document_packages", sa.Column("approval_signoff_id", sa.UUID(), nullable=True))
    op.add_column(
        "document_packages", sa.Column("issue_purpose", sa.String(length=1), nullable=True)
    )
    op.add_column("document_packages", sa.Column("issued_by", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_document_packages_source_package_id_document_packages"),
        "document_packages",
        "document_packages",
        ["source_package_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_document_packages_approval_signoff_id_review_signoffs"),
        "document_packages",
        "review_signoffs",
        ["approval_signoff_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_document_packages_issued_by_users"),
        "document_packages",
        "users",
        ["issued_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint("issue_fields", "document_packages", ISSUE_FIELDS)
    op.create_index(
        "uq_document_packages_one_issue",
        "document_packages",
        ["design_revision_id"],
        unique=True,
        postgresql_where=sa.text("package_kind = 'issue' AND status <> 'failed'"),
    )
    op.execute(PROTECT)


def downgrade() -> None:
    op.execute(OLD_PROTECT)
    op.drop_index(
        "uq_document_packages_one_issue",
        table_name="document_packages",
        postgresql_where=sa.text("package_kind = 'issue' AND status <> 'failed'"),
    )
    op.drop_constraint(op.f("ck_document_packages_issue_fields"), "document_packages")
    op.drop_constraint(
        op.f("fk_document_packages_issued_by_users"), "document_packages", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_document_packages_approval_signoff_id_review_signoffs"),
        "document_packages",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_document_packages_source_package_id_document_packages"),
        "document_packages",
        type_="foreignkey",
    )
    op.drop_column("document_packages", "issued_by")
    op.drop_column("document_packages", "issue_purpose")
    op.drop_column("document_packages", "approval_signoff_id")
    op.drop_column("document_packages", "source_package_id")
    op.drop_column("document_packages", "package_kind")
