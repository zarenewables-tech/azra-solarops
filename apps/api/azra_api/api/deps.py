"""Shared FastAPI dependencies for routers."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from azra_api.billing.payments import Http, urllib_http
from azra_api.core.email import Mailer
from azra_api.core.ratelimit import RateLimiter


def get_mailer(request: Request) -> Mailer:
    return cast(Mailer, request.app.state.mailer)


def get_rate_limiter(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.rate_limiter)


MailerDep = Annotated[Mailer, Depends(get_mailer)]
RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]


def get_payment_http(request: Request) -> Http:
    """Outbound calls to payment providers; tests replace it on ``app.state.payment_http``."""
    return cast(Http, getattr(request.app.state, "payment_http", urllib_http))


PaymentHttpDep = Annotated[Http, Depends(get_payment_http)]
