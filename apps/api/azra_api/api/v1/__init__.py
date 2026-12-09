"""Versioned REST API: /api/v1."""

from fastapi import APIRouter

from azra_api.api.v1 import auth, health, invitations, organizations
from azra_api.billing import invoice_router as invoices
from azra_api.billing import router as billing
from azra_api.cables import router as cables
from azra_api.calculations import router as calculations
from azra_api.clients import router as clients
from azra_api.dashboards import router as dashboards
from azra_api.design import router as design
from azra_api.documents import router as documents
from azra_api.equipment import router as equipment
from azra_api.files import router as files
from azra_api.monitoring import router as monitoring
from azra_api.portal import router as portal
from azra_api.projects import router as projects
from azra_api.quotes import router as quotes
from azra_api.reviews import router as reviews
from azra_api.rules import router as rules

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(invitations.router)
router.include_router(organizations.router)
router.include_router(clients.router)
router.include_router(projects.router)
router.include_router(files.router)
router.include_router(equipment.router)
router.include_router(cables.tables_router)
router.include_router(design.router)
router.include_router(cables.runs_router)
router.include_router(calculations.router)
router.include_router(documents.router)
router.include_router(documents.revision_router)
router.include_router(documents.project_router)
router.include_router(reviews.templates_router)
router.include_router(reviews.router)
router.include_router(portal.router)
router.include_router(portal.portal_router)
router.include_router(rules.rules_router)
router.include_router(rules.admin_router)
router.include_router(billing.plans_router)
router.include_router(billing.org_router)
router.include_router(billing.admin_router)
router.include_router(invoices.org_router)
router.include_router(invoices.admin_router)
router.include_router(invoices.webhook_router)
router.include_router(quotes.tax_router)
router.include_router(quotes.org_router)
router.include_router(quotes.project_router)
router.include_router(quotes.portal_router)
router.include_router(dashboards.router)
router.include_router(monitoring.router)
