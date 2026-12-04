"""Versioned REST API: /api/v1."""

from fastapi import APIRouter

from azra_api.api.v1 import auth, health, invitations, organizations

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(invitations.router)
router.include_router(organizations.router)
