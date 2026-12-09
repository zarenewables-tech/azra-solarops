"""Record unexpected errors as grouped, redacted error records (ADR 0019).

Called from the request middleware and from background jobs. It never raises: a failure to
record an error must not hide the original error or break the response.
"""

from __future__ import annotations

import hashlib
import logging
import traceback
import uuid
from types import TracebackType

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from azra_api.core.clock import utcnow
from azra_api.monitoring.models import ErrorGroup

logger = logging.getLogger(__name__)

_OWN_PACKAGES = ("azra_api", "calculation_engine", "rules_engine", "document_engine")


def location_of(tb: TracebackType | None) -> str:
    """``module:function:line`` of the innermost frame in our own code (or the innermost frame
    when none is ours). File paths are not kept: they reveal nothing useful and vary by host."""
    own: str | None = None
    last: str | None = None
    for frame, line in traceback.walk_tb(tb):
        module = str(frame.f_globals.get("__name__", "?"))
        text = f"{module}:{frame.f_code.co_name}:{line}"
        last = text
        if module.split(".")[0] in _OWN_PACKAGES:
            own = text
    return (own or last or "unknown")[:300]


def fingerprint(source: str, exception_type: str, location: str, route: str) -> str:
    key = "\n".join((source, exception_type, location, route))
    return hashlib.sha256(key.encode()).hexdigest()


def record_error(
    session_factory: sessionmaker[Session] | None,
    exc: BaseException,
    *,
    source: str,
    route: str,
    request_id: str | None = None,
    organization_id: uuid.UUID | None = None,
) -> None:
    if session_factory is None:
        return
    try:
        exc_type = f"{type(exc).__module__}.{type(exc).__qualname__}"[:200]
        where = location_of(exc.__traceback__)
        route = route[:300]
        now = utcnow()
        values = {
            "id": uuid.uuid4(),
            "fingerprint": fingerprint(source, exc_type, where, route),
            "source": source,
            "exception_type": exc_type,
            "location": where,
            "route": route,
            "occurrences": 1,
            "first_seen_at": now,
            "last_seen_at": now,
            "last_request_id": request_id,
            "last_organization_id": organization_id,
            "resolution_note": "",
        }
        stmt = insert(ErrorGroup).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ErrorGroup.fingerprint],
            set_={
                "occurrences": ErrorGroup.occurrences + 1,
                "last_seen_at": now,
                "last_request_id": request_id,
                "last_organization_id": organization_id,
                # A resolved error that happens again is reopened.
                "resolved_at": None,
                "resolved_by": None,
            },
        )
        with session_factory() as db:
            db.execute(stmt)
            db.commit()
    except Exception:  # noqa: BLE001 - recording must never break the caller
        logger.warning("could not record an error group", exc_info=False)
