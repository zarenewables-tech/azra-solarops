"""Engine factory. Connections are opened lazily on first use."""

from __future__ import annotations

from sqlalchemy import Engine, create_engine

from azra_api.core.config import Settings


def build_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": max(1, int(settings.health_check_timeout_seconds))},
    )
