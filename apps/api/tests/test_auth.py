from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy import update

from azra_api.audit.models import AuditLog
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.identity.models import AuthSession, PasswordResetToken
from azra_api.identity.sessions import CSRF_COOKIE, SESSION_COOKIE

from .conftest import STRONG_PASSWORD, ApiHarness

NEW_PASSWORD = secrets.token_urlsafe(18)  # SYNTHETIC TEST FIXTURE


def _signup_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "full_name": "Asha Rao",
        "email": "asha@example.com",
        "password": STRONG_PASSWORD,
        "organization_name": "Sunrise EPC Pvt Ltd",
        "country_code": "IN",
        "timezone": "Asia/Kolkata",
        "accept_terms": True,
    }
    body.update(overrides)
    return body


def _audit_events(harness: ApiHarness) -> list[str]:
    with harness.app.state.session_factory() as db:
        return [a.event_type for a in db.query(AuditLog).order_by(AuditLog.created_at)]


def test_signup_creates_owner_org_session_and_audit(harness: ApiHarness) -> None:
    api = harness.new_client()
    r = api.post("/api/v1/auth/signup", json=_signup_body(email="  Asha@Example.com "))

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["email"] == "asha@example.com"
    [membership] = body["memberships"]
    assert membership["role"] == "org_owner"
    assert membership["organization"]["registration_country"] == "IN"
    assert membership["organization"]["default_currency"] == "INR"
    assert membership["organization"]["default_unit_system"] == "metric"
    assert "members.manage" in membership["permissions"]
    assert api.client.cookies.get(SESSION_COOKIE)
    assert api.client.cookies.get(CSRF_COOKIE)
    assert api.get("/api/v1/auth/me").status_code == 200
    assert "organization.created" in _audit_events(harness)


def test_session_cookie_is_httponly_and_samesite(harness: ApiHarness) -> None:
    api = harness.new_client()
    r = api.post("/api/v1/auth/signup", json=_signup_body())
    cookies = r.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith(f"{SESSION_COOKIE}="))
    csrf_cookie = next(c for c in cookies if c.startswith(f"{CSRF_COOKIE}="))

    assert "HttpOnly" in session_cookie
    assert "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie


def test_us_signup_defaults(harness: ApiHarness) -> None:
    _, me = harness.signup("ops@us-epc.example.com", "US EPC", country="US")
    org = me["memberships"][0]["organization"]

    assert (org["default_currency"], org["default_unit_system"]) == ("USD", "imperial")


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"accept_terms": False}, 400),
        ({"password": "short"}, 422),
        ({"password": "asha@example.com"}, 422),
        ({"timezone": "Mars/Olympus"}, 422),
        ({"country_code": "GB"}, 422),
        ({"email": "not-an-email"}, 422),
    ],
)
def test_signup_validation(
    harness: ApiHarness, overrides: dict[str, object], expected: int
) -> None:
    r = harness.new_client().post("/api/v1/auth/signup", json=_signup_body(**overrides))

    assert r.status_code == expected, r.text


def test_signup_duplicate_email_conflicts(harness: ApiHarness) -> None:
    harness.signup("asha@example.com")
    r = harness.new_client().post("/api/v1/auth/signup", json=_signup_body())

    assert r.status_code == 409


def test_signup_can_be_disabled(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    harness = harness_factory(api_settings.model_copy(update={"allow_self_signup": False}))
    r = harness.new_client().post("/api/v1/auth/signup", json=_signup_body())

    assert r.status_code == 403


def test_login_success_and_generic_failure(harness: ApiHarness) -> None:
    harness.signup("asha@example.com")
    fresh = harness.new_client()

    wrong = fresh.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": "nope-nope-nope"}
    )
    unknown = fresh.post(
        "/api/v1/auth/login", json={"email": "who@example.com", "password": "nope-nope-nope"}
    )
    ok = fresh.post(
        "/api/v1/auth/login", json={"email": "ASHA@example.com", "password": STRONG_PASSWORD}
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid email or password."}
    assert ok.status_code == 200
    events = _audit_events(harness)
    assert events.count("auth.login_failed") == 2
    assert "auth.login" in events


def test_logout_revokes_session(harness: ApiHarness) -> None:
    api, _ = harness.signup("asha@example.com")
    token = api.client.cookies.get(SESSION_COOKIE)

    assert api.post("/api/v1/auth/logout").status_code == 204
    # Even replaying the old cookie fails: the session is revoked server-side.
    api.client.cookies.set(SESSION_COOKIE, token or "")
    assert api.get("/api/v1/auth/me").status_code == 401


def test_writes_require_csrf_token(harness: ApiHarness) -> None:
    api, _ = harness.signup("asha@example.com")

    missing = api.client.post("/api/v1/auth/logout")
    wrong = api.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "forged-token-value"})

    assert missing.status_code == wrong.status_code == 403
    assert api.get("/api/v1/auth/me").status_code == 200


def test_cross_site_origin_is_rejected(harness: ApiHarness) -> None:
    api = harness.new_client()

    evil = api.post(
        "/api/v1/auth/signup", json=_signup_body(), headers={"Origin": "https://evil.example"}
    )
    good = api.post(
        "/api/v1/auth/signup", json=_signup_body(), headers={"Origin": "http://localhost:8080"}
    )

    assert evil.status_code == 403
    assert good.status_code == 201


def test_idle_and_expired_sessions_are_rejected(harness: ApiHarness) -> None:
    api, _ = harness.signup("asha@example.com")
    with harness.app.state.session_factory() as db:
        db.execute(update(AuthSession).values(last_seen_at=utcnow() - timedelta(days=2)))
        db.commit()

    assert api.get("/api/v1/auth/me").status_code == 401


def test_password_reset_flow(harness: ApiHarness) -> None:
    owner, _ = harness.signup("asha@example.com")
    anon = harness.new_client()

    unknown = anon.post("/api/v1/auth/password-reset", json={"email": "nobody@example.com"})
    known = anon.post("/api/v1/auth/password-reset", json={"email": "asha@example.com"})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()
    assert [e.to for e in harness.outbox] == ["asha@example.com"]

    token = harness.last_link_token("asha@example.com")
    weak = anon.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "short"}
    )
    assert weak.status_code == 422
    done = anon.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert done.status_code == 204

    reused = anon.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert reused.status_code == 400
    assert owner.get("/api/v1/auth/me").status_code == 401  # existing sessions revoked
    old = anon.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": STRONG_PASSWORD}
    )
    new = anon.post(
        "/api/v1/auth/login", json={"email": "asha@example.com", "password": NEW_PASSWORD}
    )
    assert (old.status_code, new.status_code) == (401, 200)


def test_expired_reset_token_is_rejected(harness: ApiHarness) -> None:
    harness.signup("asha@example.com")
    anon = harness.new_client()
    anon.post("/api/v1/auth/password-reset", json={"email": "asha@example.com"})
    token = harness.last_link_token("asha@example.com")
    with harness.app.state.session_factory() as db:
        db.execute(update(PasswordResetToken).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()

    r = anon.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": NEW_PASSWORD}
    )

    assert r.status_code == 400


def test_login_is_rate_limited(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    harness = harness_factory(api_settings.model_copy(update={"rate_limit_login_per_minute": 3}))
    anon = harness.new_client()
    body = {"email": "asha@example.com", "password": "wrong-password-x"}

    statuses = [anon.post("/api/v1/auth/login", json=body).status_code for _ in range(4)]

    assert statuses == [401, 401, 401, 429]


def test_me_requires_sign_in(harness: ApiHarness) -> None:
    assert harness.new_client().get("/api/v1/auth/me").status_code == 401
