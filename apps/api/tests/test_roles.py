from __future__ import annotations

from azra_api.identity.roles import (
    CLIENT_ROLES,
    INTERNAL_ROLES,
    ROLE_LABELS,
    ROLE_PERMISSIONS,
    Permission,
    Role,
    has_permission,
    permissions_for,
)


def test_every_permission_and_role_is_mapped() -> None:
    assert set(ROLE_PERMISSIONS) == set(Permission)
    assert set(ROLE_LABELS) == set(Role)


# Independent engineering review acts belong to engineers, never to a management role.
ENGINEERING_ONLY = {Permission.QA_CHECK, Permission.REVIEW_APPROVE, Permission.DOCUMENTS_ISSUE}
PORTAL = {Permission.PORTAL_READ, Permission.PORTAL_COMMENT, Permission.PORTAL_DECIDE}


def test_owner_has_every_permission_except_engineering_review_and_the_portal() -> None:
    assert permissions_for(Role.ORG_OWNER) == sorted(
        set(Permission) - ENGINEERING_ONLY - PORTAL, key=str
    )


def test_only_engineers_check_and_approve() -> None:
    assert {r for r in Role if has_permission(r, Permission.QA_CHECK)} == {
        Role.QA_CHECKER,
        Role.APPROVING_ENGINEER,
    }
    assert {r for r in Role if has_permission(r, Permission.REVIEW_APPROVE)} == {
        Role.APPROVING_ENGINEER
    }


def test_client_roles_only_reach_the_organisation_and_the_portal() -> None:
    assert permissions_for(Role.CLIENT_VIEWER) == [Permission.ORG_READ, Permission.PORTAL_READ]
    assert permissions_for(Role.CLIENT_ADMIN) == sorted({Permission.ORG_READ, *PORTAL}, key=str)


def test_external_reviewer_only_reads_the_organisation() -> None:
    assert permissions_for(Role.EXTERNAL_REVIEWER) == [Permission.ORG_READ]


def test_portal_permissions_belong_to_client_roles_only() -> None:
    for permission in PORTAL:
        assert ROLE_PERMISSIONS[permission] <= CLIENT_ROLES
    assert CLIENT_ROLES.isdisjoint(INTERNAL_ROLES)


def test_only_owner_manages_billing() -> None:
    assert [r for r in Role if has_permission(r, Permission.BILLING_MANAGE)] == [Role.ORG_OWNER]
