"""Shared FastAPI dependencies for routers."""

from __future__ import annotations

from typing import Annotated, cast

from fastapi import Depends, Request

from azra_api.core.email import Mailer
from azra_api.core.ratelimit import RateLimiter


def get_mailer(request: Request) -> Mailer:
    return cast(Mailer, request.app.state.mailer)


def get_rate_limiter(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.rate_limiter)


MailerDep = Annotated[Mailer, Depends(get_mailer)]
RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
