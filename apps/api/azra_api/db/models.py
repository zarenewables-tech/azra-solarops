"""Import every model module so Base.metadata is complete (Alembic autogenerate, tests)."""

from azra_api.audit import models as audit_models
from azra_api.billing import models as billing_models
from azra_api.cables import models as cable_models
from azra_api.calculations import models as calculation_models
from azra_api.clients import models as client_models
from azra_api.design import models as design_models
from azra_api.documents import models as document_models
from azra_api.equipment import models as equipment_models
from azra_api.files import models as file_models
from azra_api.identity import models as identity_models
from azra_api.monitoring import models as monitoring_models
from azra_api.portal import models as portal_models
from azra_api.projects import models as project_models
from azra_api.quotes import models as quote_models
from azra_api.reviews import models as review_models
from azra_api.rules import models as rule_models

__all__ = [
    "audit_models",
    "billing_models",
    "cable_models",
    "calculation_models",
    "client_models",
    "design_models",
    "document_models",
    "equipment_models",
    "file_models",
    "identity_models",
    "monitoring_models",
    "portal_models",
    "project_models",
    "quote_models",
    "review_models",
    "rule_models",
]
