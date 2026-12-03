"""Application settings, loaded from environment variables (see .env.example).

Secrets are never hard-coded here. Defaults are only safe for local development;
`Settings` refuses to start in staging/production with insecure defaults.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal, cast

from fastapi import Request
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["local", "test", "staging", "production"]

INSECURE_SECRET_PLACEHOLDER = "change-me-local-only"  # noqa: S105 - documented placeholder
MIN_PRODUCTION_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: AppEnv = "local"
    app_name: str = "Azra SolarOps API"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://azra:azra_local_password@localhost:5432/azra_solarops"
    )
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    secret_key: SecretStr = SecretStr(INSECURE_SECRET_PLACEHOLDER)

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    enable_api_docs: bool = True
    git_commit: str = "unknown"
    health_check_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _guard_deployed_environments(self) -> Settings:
        if self.app_env in ("staging", "production"):
            secret = self.secret_key.get_secret_value()
            if secret == INSECURE_SECRET_PLACEHOLDER or len(secret) < MIN_PRODUCTION_SECRET_LENGTH:
                msg = (
                    "SECRET_KEY must be set to a random value of at least "
                    f"{MIN_PRODUCTION_SECRET_LENGTH} characters in {self.app_env}."
                )
                raise ValueError(msg)
            if "*" in self.cors_origins:
                msg = "CORS_ORIGINS must not contain '*' in staging/production."
                raise ValueError(msg)
        return self

    @property
    def is_deployed(self) -> bool:
        return self.app_env in ("staging", "production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_app_settings(request: Request) -> Settings:
    """FastAPI dependency: the Settings the running app was created with."""
    return cast(Settings, request.app.state.settings)
