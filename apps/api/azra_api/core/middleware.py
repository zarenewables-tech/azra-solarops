"""HTTP middleware: request correlation id and baseline security headers."""

from __future__ import annotations

import logging
import re
import sys
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from azra_api.core.logging import request_id_var
from azra_api.monitoring.recorder import record_error

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")
_DOCS_PATHS = ("/api/docs", "/api/redoc", "/api/openapi.json")

CallNext = Callable[[Request], Awaitable[Response]]

logger = logging.getLogger(__name__)


_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def install_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def origin_check_middleware(request: Request, call_next: CallNext) -> Response:
        """Reject cross-site state-changing browser requests (CSRF defence in depth).

        Browsers always send Origin on cross-site POST/PUT/PATCH/DELETE. Requests without it
        (server-to-server, curl) still need a valid session + CSRF token for any write that
        requires sign-in.
        """
        origin = request.headers.get("origin")
        if request.method in _UNSAFE_METHODS and origin:
            trusted: set[str] = request.app.state.settings.trusted_origins
            if origin.rstrip("/") not in trusted:
                return JSONResponse({"detail": "Request origin not allowed."}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: CallNext) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else str(uuid.uuid4())
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        except Exception:
            # Answer here rather than letting Starlette's outer handler do it, so the 500
            # still carries the request id for log correlation. No exception text is returned.
            logger.exception("unhandled error on %s %s", request.method, request.url.path)
            _record(request, request_id)
            response = JSONResponse(
                {"detail": "Internal server error", "request_id": request_id},
                status_code=500,
            )
        finally:
            request_id_var.reset(token)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: CallNext) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        if not request.url.path.startswith(_DOCS_PATHS):
            # JSON API: nothing should ever be rendered or framed from these responses.
            response.headers.setdefault(
                "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
            )
        return response


def _record(request: Request, request_id: str) -> None:
    """Group the error for the monitoring page (ADR 0019): class, code location and route
    template only. The exception message and request data are not stored."""
    exc = sys.exc_info()[1]
    if exc is None:  # pragma: no cover - only called from an except block
        return
    route = request.scope.get("route")
    template = getattr(route, "path", None) or "unmatched route"
    record_error(
        getattr(request.app.state, "session_factory", None),
        exc,
        source="api",
        route=f"{request.method} {template}",
        request_id=request_id,
    )
