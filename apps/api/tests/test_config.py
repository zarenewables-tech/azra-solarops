from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from azra_api.core.config import INSECURE_SECRET_PLACEHOLDER, Settings

STRONG_SECRET = secrets.token_urlsafe(48)


@pytest.mark.parametrize("env", ["staging", "production"])
def test_deployed_env_rejects_placeholder_secret(env: str) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(app_env=env, secret_key=INSECURE_SECRET_PLACEHOLDER)


def test_deployed_env_rejects_short_secret() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(app_env="production", secret_key=secrets.token_urlsafe(8))


def test_deployed_env_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            app_env="production",
            secret_key=STRONG_SECRET,
            session_cookie_secure=True,
            cors_origins="*",
        )


def test_deployed_env_requires_secure_cookies() -> None:
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE"):
        Settings(app_env="production", secret_key=STRONG_SECRET, session_cookie_secure=False)


def test_deployed_env_rejects_memory_mail_backend() -> None:
    with pytest.raises(ValidationError, match="MAIL_BACKEND"):
        Settings(
            app_env="staging",
            secret_key=STRONG_SECRET,
            session_cookie_secure=True,
            mail_backend="memory",
        )


def test_deployed_env_accepts_strong_secret() -> None:
    settings = Settings(app_env="production", secret_key=STRONG_SECRET, session_cookie_secure=True)

    assert settings.is_deployed


def test_local_env_allows_placeholder_secret() -> None:
    assert Settings(app_env="local").secret_key.get_secret_value() == INSECURE_SECRET_PLACEHOLDER


def test_cors_origins_parsed_from_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")

    assert Settings().cors_origins == ["http://a.test", "http://b.test"]


def test_secrets_are_masked_in_repr() -> None:
    secret = secrets.token_urlsafe(32)
    settings = Settings(secret_key=secret)

    assert secret not in repr(settings)
