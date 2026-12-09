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

    # ---- Web / sessions (Sprint 1) ----
    web_base_url: str = "http://localhost:8080"
    session_cookie_secure: bool = False
    session_ttl_hours: int = Field(default=168, ge=1, le=24 * 90)
    session_idle_minutes: int = Field(default=720, ge=5)
    invite_ttl_hours: int = Field(default=168, ge=1, le=24 * 30)
    password_reset_ttl_minutes: int = Field(default=60, ge=5, le=24 * 60)
    allow_self_signup: bool = True

    # ---- Rate limits (per client IP unless stated) ----
    rate_limit_login_per_minute: int = Field(default=10, ge=1)
    rate_limit_signup_per_hour: int = Field(default=10, ge=1)
    rate_limit_password_reset_per_hour: int = Field(default=5, ge=1)

    # ---- Email ----
    mail_backend: Literal["smtp", "memory", "disabled"] = "smtp"
    mail_from: str = "Azra SolarOps <no-reply@azra-solarops.local>"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False

    # ---- Payments (Sprint 9, ADR 0017) ----
    # Each provider stays switched off until its keys are set. India: Razorpay; US: Stripe
    # (subject to Azra's merchant eligibility and the providers' current terms).
    razorpay_key_id: str | None = None
    razorpay_key_secret: SecretStr | None = None
    razorpay_webhook_secret: SecretStr | None = None
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    # Stripe signs a timestamp; older deliveries are refused (replay protection).
    payment_webhook_tolerance_seconds: int = 300
    # Payment requests are numbered <prefix>000001 ... (not statutory tax invoice numbers).
    invoice_number_prefix: str = "AZ-PR-"

    # ---- Project files (Sprint 2) ----
    # "local" keeps files on the API server's disk; an S3-compatible backend follows in Sprint 10.
    file_storage_backend: Literal["local"] = "local"
    # "rq": a worker process (`make worker`) renders documents; "inline": the API renders them
    # straight after the request (tests and single-process demos).
    job_backend: Literal["rq", "inline"] = "rq"
    file_storage_path: str = "./var/files"
    # Monitoring (ADR 0019). Alerts go to these addresses, or to every platform admin when blank.
    alert_emails: Annotated[list[str], NoDecode] = Field(default_factory=list)
    alert_repeat_minutes: int = Field(default=60, ge=5, le=24 * 60)
    job_queued_alert_minutes: int = Field(default=15, ge=1, le=24 * 60)
    job_running_alert_minutes: int = Field(default=30, ge=1, le=24 * 60)
    # Backups and the restore drill (ADR 0019). Commands may be wrapped, e.g.
    # "docker compose exec -T postgres pg_dump" on a developer machine.
    backup_dir: str = "./var/backups"
    backup_retention_days: int = Field(default=30, ge=1, le=3650)
    pg_dump_command: str = "pg_dump"
    pg_restore_command: str = "pg_restore"
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1024, le=1024 * 1024 * 1024)
    rate_limit_upload_per_hour: int = Field(default=300, ge=1)
    # Malware scanning of uploads (ADR 0021). "none" stores files marked "not scanned".
    malware_scanner: Literal["none", "clamav"] = "none"
    clamav_host: str = "clamav"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: float = Field(default=60.0, gt=0, le=600)

    @field_validator("cors_origins", "alert_emails", mode="before")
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
            if not self.session_cookie_secure:
                msg = "SESSION_COOKIE_SECURE must be true in staging/production."
                raise ValueError(msg)
            if self.mail_backend == "memory":
                msg = "MAIL_BACKEND=memory is for tests only."
                raise ValueError(msg)
        return self

    @property
    def trusted_origins(self) -> set[str]:
        """Origins allowed to make state-changing browser requests."""
        return {*self.cors_origins, self.web_base_url.rstrip("/")}

    @property
    def is_deployed(self) -> bool:
        return self.app_env in ("staging", "production")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_app_settings(request: Request) -> Settings:
    """FastAPI dependency: the Settings the running app was created with."""
    return cast(Settings, request.app.state.settings)
