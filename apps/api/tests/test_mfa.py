"""Two-step sign-in (TOTP + recovery codes) and the platform-admin requirement (ADR 0020).

# SYNTHETIC TEST FIXTURE — not design data. Accounts below exercise the software only. The TOTP
# vectors are the published RFC 6238 Appendix B test values.
"""

from __future__ import annotations

import base64
import uuid
from types import SimpleNamespace
from typing import Any, cast
from urllib.parse import unquote
from xml.etree import ElementTree

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from azra_api.core.config import Settings
from azra_api.identity import mfa, mfa_service
from azra_api.identity.deps import CurrentUser, require_platform_admin
from azra_api.identity.models import User

from .conftest import STRONG_PASSWORD, Api, ApiHarness

RFC_KEY = b"12345678901234567890"


@pytest.mark.parametrize(
    ("t", "expected"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_totp_matches_rfc_6238_vectors(t: int, expected: str) -> None:
    assert mfa.hotp(RFC_KEY, t // 30, digits=8) == expected


def test_matching_step_allows_one_step_of_drift() -> None:
    secret = base64.b32encode(RFC_KEY).decode()
    now = 1_000_000.0
    step = mfa.time_step(now)
    assert mfa.matching_step(secret, mfa.hotp(RFC_KEY, step), now) == step
    assert mfa.matching_step(secret, mfa.hotp(RFC_KEY, step + 1), now) == step + 1
    assert mfa.matching_step(secret, mfa.hotp(RFC_KEY, step - 2), now) is None
    assert mfa.matching_step(secret, "12ab56", now) is None


def test_challenge_and_secret_encryption() -> None:
    user = uuid.uuid4()
    token = mfa.issue_challenge("k" * 40, user, now=1000)
    assert mfa.read_challenge("k" * 40, token, now=1100) == user
    assert mfa.read_challenge("k" * 40, token, now=1000 + mfa.CHALLENGE_SECONDS + 1) is None
    assert mfa.read_challenge("other-key" * 5, token, now=1100) is None
    assert mfa.read_challenge("k" * 40, token.replace(str(user), str(uuid.uuid4())), 1100) is None
    sealed = mfa.encrypt_secret("k" * 40, "ABCDEF")
    assert "ABCDEF" not in sealed
    assert mfa.decrypt_secret("k" * 40, sealed) == "ABCDEF"
    assert mfa.decrypt_secret("other-key" * 5, sealed) is None
    assert len(set(mfa.new_recovery_codes())) == mfa.RECOVERY_CODE_COUNT
    assert mfa.hash_recovery_code("ABCDE-fghjk") == mfa.hash_recovery_code("abcdefghjk")


def _code(secret: str, step: int | None = None) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    return mfa.hotp(key, mfa.time_step() if step is None else step)


def _login(h: ApiHarness, email: str) -> tuple[Api, Any]:
    api = h.new_client()
    r = api.post("/api/v1/auth/login", json={"email": email, "password": STRONG_PASSWORD})
    assert r.status_code == 200, r.text
    return api, r.json()


def test_two_step_sign_in_flow(harness: ApiHarness) -> None:
    email = "owner@mfa-flow.example.com"
    owner, _ = harness.signup(email, "Synthetic EPC")
    assert owner.get("/api/v1/auth/mfa").json()["enabled"] is False

    setup = owner.post("/api/v1/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/Azra%20SolarOps")
    qr = setup.json()["qr_code"]
    assert qr.startswith("data:image/svg+xml")
    # A standalone SVG image only renders with its namespace (svg_inline() leaves it out).
    svg = ElementTree.fromstring(unquote(qr.split(",", 1)[1]))  # noqa: S314 - our own output
    assert svg.tag == "{http://www.w3.org/2000/svg}svg"

    enable = "/api/v1/auth/mfa/enable"
    wrong_pw = owner.post(enable, json={"password": "not-the-password", "code": _code(secret)})
    assert wrong_pw.status_code == 403
    wrong_code = owner.post(enable, json={"password": STRONG_PASSWORD, "code": "000000"})
    assert wrong_code.status_code in (403, 422)
    # A session signed in elsewhere with the password alone (e.g. by someone who stole it).
    elsewhere, _ = _login(harness, email)
    # Fixed steps keep the test exact across a 30-second boundary.
    step0 = mfa.time_step()
    on = owner.post(enable, json={"password": STRONG_PASSWORD, "code": _code(secret, step0)})
    assert on.status_code == 200, on.text
    codes = on.json()["recovery_codes"]
    assert len(codes) == 10
    status = owner.get("/api/v1/auth/mfa").json()
    assert (status["enabled"], status["recovery_codes_left"]) == (True, 10)
    assert owner.get("/api/v1/auth/me").json()["user"]["mfa_enabled"] is True
    # Turning it on signs out every other session, but not the one that turned it on.
    assert elsewhere.get("/api/v1/auth/me").status_code == 401

    # Password alone no longer signs in.
    api, first = _login(harness, email)
    assert first["mfa_required"] is True
    assert api.get("/api/v1/auth/me").status_code == 401
    verify = "/api/v1/auth/mfa/verify"
    assert (
        api.post(verify, json={"challenge": first["challenge"], "code": "000000"}).status_code
        == 401
    )
    assert api.post(verify, json={"challenge": "bogus" * 4, "code": "000000"}).status_code == 401
    # The code used to switch it on can't be replayed; the next one works.
    replay = api.post(verify, json={"challenge": first["challenge"], "code": _code(secret, step0)})
    assert replay.status_code == 401
    ok = api.post(verify, json={"challenge": first["challenge"], "code": _code(secret, step0 + 1)})
    assert ok.status_code == 200, ok.text
    assert api.get("/api/v1/auth/me").status_code == 200

    # A recovery code works once.
    api2, second = _login(harness, email)
    used = api2.post(verify, json={"challenge": second["challenge"], "code": codes[0].upper()})
    assert used.status_code == 200, used.text
    api3, third = _login(harness, email)
    assert (
        api3.post(verify, json={"challenge": third["challenge"], "code": codes[0]}).status_code
        == 401
    )
    assert owner.get("/api/v1/auth/mfa").json()["recovery_codes_left"] == 9

    # New codes replace the old ones; switching off needs the password and a code.
    regen = owner.post(
        "/api/v1/auth/mfa/recovery-codes", json={"password": STRONG_PASSWORD, "code": codes[1]}
    )
    assert regen.status_code == 200, regen.text
    new_codes = regen.json()["recovery_codes"]
    off = "/api/v1/auth/mfa/disable"
    assert owner.post(off, json={"password": STRONG_PASSWORD, "code": codes[2]}).status_code == 403
    assert (
        owner.post(off, json={"password": STRONG_PASSWORD, "code": new_codes[0]}).status_code == 204
    )
    _api4, plain = _login(harness, email)
    assert "mfa_required" not in plain
    assert plain["user"]["mfa_enabled"] is False


def test_platform_admins_need_two_step_sign_in_in_production() -> None:
    def call(env: str, mfa_on: bool, admin: bool = True) -> None:
        user = SimpleNamespace(is_platform_admin=admin, mfa_enabled=mfa_on)
        current = cast(CurrentUser, SimpleNamespace(user=user, session=None))
        settings = cast(Settings, SimpleNamespace(app_env=env))
        require_platform_admin(current, settings)

    call("development", mfa_on=False)
    call("production", mfa_on=True)
    for env in ("staging", "production"):
        with pytest.raises(HTTPException) as refused:
            call(env, mfa_on=False)
        assert refused.value.status_code == 403
        assert "two-step sign-in" in str(refused.value.detail)
    with pytest.raises(HTTPException):
        call("production", mfa_on=True, admin=False)


def test_a_code_cannot_be_used_twice_by_racing_requests(
    harness: ApiHarness, api_settings: Settings
) -> None:
    """Two requests that both loaded the user before either saved: only one may pass."""
    email = "owner@mfa-race.example.com"
    owner, _ = harness.signup(email, "Synthetic EPC")
    secret = owner.post("/api/v1/auth/mfa/setup").json()["secret"]
    step0 = mfa.time_step()
    on = owner.post(
        "/api/v1/auth/mfa/enable", json={"password": STRONG_PASSWORD, "code": _code(secret, step0)}
    )
    assert on.status_code == 200, on.text
    code = _code(secret, step0 + 1)

    factory = harness.app.state.session_factory
    with factory() as first, factory() as second:
        user_a = first.scalars(select(User).where(User.email_normalized == email)).one()
        user_b = second.scalars(select(User).where(User.email_normalized == email)).one()
        assert user_a.mfa_last_step == user_b.mfa_last_step == step0
        assert mfa_service.check_code(first, api_settings, user_a, code) == "totp"
        first.commit()
        # user_b still holds the old last step in memory; the database decides.
        assert mfa_service.check_code(second, api_settings, user_b, code) is None
        second.rollback()
