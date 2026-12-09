"""Project team assignments and member workload settings (Sprint 10 part 1, ADR 0018)

Revision ID: 7b3d9e1f5a42
Revises: 2e8a4c6f9d15
Create Date: 2026-12-09 01:04:00.886994+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "7b3d9e1f5a42"
down_revision: str | None = "2e8a4c6f9d15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "organization_memberships",
        sa.Column(
            "skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.add_column(
        "organization_memberships",
        sa.Column("capacity_active_projects", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_organization_memberships_capacity_range"),
        "organization_memberships",
        "capacity_active_projects IS NULL OR capacity_active_projects BETWEEN 1 AND 200",
    )
    op.add_column("projects", sa.Column("design_engineer_id", sa.UUID(), nullable=True))
    op.add_column("projects", sa.Column("qa_checker_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_projects_design_engineer_id_users"),
        "projects",
        "users",
        ["design_engineer_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_projects_qa_checker_id_users"),
        "projects",
        "users",
        ["qa_checker_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_projects_qa_checker_id_users"), "projects", type_="foreignkey")
    op.drop_constraint(op.f("fk_projects_design_engineer_id_users"), "projects", type_="foreignkey")
    op.drop_column("projects", "qa_checker_id")
    op.drop_column("projects", "design_engineer_id")
    op.drop_constraint(
        op.f("ck_organization_memberships_capacity_range"),
        "organization_memberships",
        type_="check",
    )
    op.drop_column("organization_memberships", "capacity_active_projects")
    op.drop_column("organization_memberships", "skills")
