"""Import every model module so Base.metadata is complete (Alembic autogenerate, tests)."""

from azra_api.audit import models as audit_models
from azra_api.identity import models as identity_models

__all__ = ["audit_models", "identity_models"]
