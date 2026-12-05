from __future__ import annotations

import os
import re
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import create_engine, text

from azra_api.api.v1.health import get_dependency_checks
from azra_api.core.config import Settings, get_settings
from azra_api.core.email import Mailer, OutgoingEmail
from azra_api.health import DependencyCheck, DependencyStatus
from azra_api.identity.sessions import CSRF_COOKIE, CSRF_HEADER
from azra_api.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://azra:azra_local_password@localhost:5432/azra_test",
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
# SYNTHETIC TEST FIXTURE: random per test run, satisfies the password policy.
STRONG_PASSWORD = secrets.token_urlsafe(18)


def _fake_check(name: str, ok: bool) -> DependencyCheck:
    def check() -> DependencyStatus:
        return DependencyStatus(
            name=name,
            status="ok" if ok else "error",
            latency_ms=0.0,
            detail=None if ok else "ConnectionError",
        )

    return check


@pytest.fixture
def settings() -> Settings:
    return Settings(app_env="test", log_format="console", git_commit="test-sha")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_client(settings: Settings) -> Iterator[object]:
    """Build a client whose readiness checks are replaced by fakes."""
    clients: list[TestClient] = []

    def factory(*, postgres_ok: bool, redis_ok: bool) -> TestClient:
        app = create_app(settings)
        app.dependency_overrides[get_dependency_checks] = lambda: [
            _fake_check("postgres", postgres_ok),
            _fake_check("redis", redis_ok),
        ]
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


# ------------------------------------------------------------------ database-backed API tests


def _ensure_database(url: str) -> None:
    match = re.match(r"^postgresql\+psycopg://([^:]+):([^@]+)@([^:/]+):(\d+)/(\w+)$", url)
    if not match:
        pytest.fail(f"TEST_DATABASE_URL has an unexpected format: {url!r}")
    user, password, host, port, name = match.groups()
    try:
        with psycopg.connect(
            user=user,
            password=password,
            host=host,
            port=int(port),
            dbname="postgres",
            autocommit=True,
            connect_timeout=3,
        ) as conn:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
            ).fetchone()
            if not exists:
                conn.execute(f'CREATE DATABASE "{name}"')
    except psycopg.OperationalError:
        pytest.fail(
            "API tests need PostgreSQL and Redis. Start them with "
            "`docker compose up -d postgres redis`, or set TEST_DATABASE_URL / TEST_REDIS_URL."
        )


@pytest.fixture(scope="session")
def migrated_database() -> str:
    from alembic import command
    from alembic.config import Config

    _ensure_database(TEST_DATABASE_URL)
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    get_settings.cache_clear()
    try:
        command.upgrade(Config(str(REPO_ROOT / "alembic.ini")), "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()
    return TEST_DATABASE_URL


def _reset_state(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as conn:
        tables = conn.execute(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'alembic_version'"
            )
        ).scalars()
        names = ", ".join(f'"{t}"' for t in tables)
        if names:
            conn.execute(text(f"TRUNCATE {names} CASCADE"))
    engine.dispose()
    Redis.from_url(TEST_REDIS_URL).flushdb()


@pytest.fixture
def api_settings(migrated_database: str, tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        log_format="console",
        database_url=migrated_database,
        redis_url=TEST_REDIS_URL,
        mail_backend="memory",
        rate_limit_login_per_minute=1000,
        rate_limit_signup_per_hour=1000,
        rate_limit_password_reset_per_hour=1000,
        rate_limit_upload_per_hour=1000,
        file_storage_path=str(tmp_path / "files"),
    )


@dataclass
class Api:
    """A browser-like client: keeps cookies and sends the CSRF header on writes."""

    client: TestClient

    def _headers(self, extra: dict[str, str] | None) -> dict[str, str]:
        headers = dict(extra or {})
        csrf = self.client.cookies.get(CSRF_COOKIE)
        if csrf:
            headers.setdefault(CSRF_HEADER, csrf)
        return headers

    def get(self, url: str, **kw: Any) -> Any:
        return self.client.get(url, **kw)

    def post(self, url: str, json: Any = None, headers: dict[str, str] | None = None) -> Any:
        return self.client.post(url, json=json, headers=self._headers(headers))

    def patch(self, url: str, json: Any = None, headers: dict[str, str] | None = None) -> Any:
        return self.client.patch(url, json=json, headers=self._headers(headers))

    def put(self, url: str, json: Any = None, headers: dict[str, str] | None = None) -> Any:
        return self.client.put(url, json=json, headers=self._headers(headers))

    def delete(self, url: str, headers: dict[str, str] | None = None) -> Any:
        return self.client.delete(url, headers=self._headers(headers))

    def upload(
        self,
        url: str,
        filename: str,
        content: bytes,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self.client.post(
            url,
            files={"file": (filename, content, "application/octet-stream")},
            data=data or {},
            headers=self._headers(headers),
        )

    def upload_files(self, url: str, files: dict[str, tuple[str, bytes, str]]) -> Any:
        return self.client.post(url, files=files, headers=self._headers(None))


@dataclass
class ApiHarness:
    app: FastAPI
    new_client: Callable[[], Api]

    @property
    def outbox(self) -> list[OutgoingEmail]:
        mailer: Mailer = self.app.state.mailer
        return mailer.outbox

    def last_link_token(self, to: str) -> str:
        for email in reversed(self.outbox):
            if email.to == to:
                match = re.search(r"token=([A-Za-z0-9_\-]+)", email.text)
                assert match, "email has no token link"
                return match.group(1)
        raise AssertionError(f"no email sent to {to}")

    def signup(
        self, email: str, org: str = "Org", country: str = "IN"
    ) -> tuple[Api, dict[str, Any]]:
        api = self.new_client()
        response = api.post(
            "/api/v1/auth/signup",
            json={
                "full_name": f"Owner of {org}",
                "email": email,
                "password": STRONG_PASSWORD,
                "organization_name": org,
                "country_code": country,
                "timezone": "Asia/Kolkata" if country == "IN" else "America/Chicago",
                "accept_terms": True,
            },
        )
        assert response.status_code == 201, response.text
        return api, response.json()

    def invite_and_join(
        self, owner: Api, org_id: str, email: str, role: str, client_id: str | None = None
    ) -> tuple[Api, dict[str, Any]]:
        """Client roles need a client company: one is created when none is given."""
        if role.startswith("client_") and client_id is None:
            # SYNTHETIC TEST FIXTURE — not design data
            made = owner.post(
                f"/api/v1/organizations/{org_id}/clients",
                json={"company_name": f"Synthetic client for {email}"},
            )
            assert made.status_code == 201, made.text
            client_id = made.json()["id"]
        body: dict[str, Any] = {"email": email, "role": role}
        if client_id is not None:
            body["client_id"] = client_id
        r = owner.post(f"/api/v1/organizations/{org_id}/invitations", json=body)
        assert r.status_code == 201, r.text
        member = self.new_client()
        r = member.post(
            "/api/v1/invitations/accept",
            json={
                "token": self.last_link_token(email),
                "full_name": "Member",
                "password": STRONG_PASSWORD,
            },
        )
        assert r.status_code == 200, r.text
        return member, r.json()


@pytest.fixture
def harness_factory(migrated_database: str) -> Iterator[Callable[[Settings], ApiHarness]]:
    entered: list[TestClient] = []

    def factory(settings: Settings) -> ApiHarness:
        _reset_state(migrated_database)
        app = create_app(settings)
        first = TestClient(app)
        first.__enter__()  # runs lifespan once: engine, redis, session factory
        entered.append(first)

        def new_client() -> Api:
            return Api(TestClient(app))

        return ApiHarness(app=app, new_client=new_client)

    yield factory
    for c in entered:
        c.__exit__(None, None, None)


@pytest.fixture
def harness(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> ApiHarness:
    return harness_factory(api_settings)
