"""Organisation roles and the permission matrix (blueprint section 6).

The matrix is code, not data, so that a permission change is reviewed, tested and versioned
like any other code change. Platform Super Admin is a user flag (`users.is_platform_admin`),
not an organisation role, and is never assignable through organisation APIs.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    ORG_OWNER = "org_owner"
    ORG_ADMIN = "org_admin"
    SALES_ESTIMATOR = "sales_estimator"
    PROJECT_MANAGER = "project_manager"
    DESIGN_ENGINEER = "design_engineer"
    CAD_DESIGNER = "cad_designer"
    QA_CHECKER = "qa_checker"
    APPROVING_ENGINEER = "approving_engineer"
    CLIENT_ADMIN = "client_admin"
    CLIENT_VIEWER = "client_viewer"
    EXTERNAL_REVIEWER = "external_reviewer"


class Permission(StrEnum):
    ORG_READ = "org.read"
    ORG_UPDATE = "org.update"
    MEMBERS_READ = "members.read"
    MEMBERS_MANAGE = "members.manage"
    AUDIT_READ = "audit.read"
    BILLING_MANAGE = "billing.manage"


ROLE_LABELS: dict[Role, str] = {
    Role.ORG_OWNER: "Organisation Owner",
    Role.ORG_ADMIN: "Organisation Admin",
    Role.SALES_ESTIMATOR: "Sales / Estimator",
    Role.PROJECT_MANAGER: "Project Manager",
    Role.DESIGN_ENGINEER: "Design Engineer",
    Role.CAD_DESIGNER: "CAD Designer",
    Role.QA_CHECKER: "QA / Checker Engineer",
    Role.APPROVING_ENGINEER: "Approving Engineer",
    Role.CLIENT_ADMIN: "Client Admin",
    Role.CLIENT_VIEWER: "Client Viewer",
    Role.EXTERNAL_REVIEWER: "External Reviewer",
}

INTERNAL_ROLES: frozenset[Role] = frozenset(
    {
        Role.ORG_OWNER,
        Role.ORG_ADMIN,
        Role.SALES_ESTIMATOR,
        Role.PROJECT_MANAGER,
        Role.DESIGN_ENGINEER,
        Role.CAD_DESIGNER,
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    }
)

_ALL = frozenset(Role)
_ADMINS = frozenset({Role.ORG_OWNER, Role.ORG_ADMIN})

ROLE_PERMISSIONS: dict[Permission, frozenset[Role]] = {
    Permission.ORG_READ: _ALL,
    Permission.ORG_UPDATE: _ADMINS,
    Permission.MEMBERS_READ: INTERNAL_ROLES,
    Permission.MEMBERS_MANAGE: _ADMINS,
    Permission.AUDIT_READ: _ADMINS,
    Permission.BILLING_MANAGE: frozenset({Role.ORG_OWNER}),
}


def has_permission(role: Role, permission: Permission) -> bool:
    return role in ROLE_PERMISSIONS[permission]


def permissions_for(role: Role) -> list[Permission]:
    return sorted((p for p, roles in ROLE_PERMISSIONS.items() if role in roles), key=str)
