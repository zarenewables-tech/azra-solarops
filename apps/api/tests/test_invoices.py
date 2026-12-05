"""Invoices, online payment and provider webhooks (Sprint 9 part 3, ADR 0017).

# SYNTHETIC TEST FIXTURE — not design data, not Azra's prices, not real provider keys,
# payments or tax rates. Every secret, id and amount below exercises the software only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.billing import payments
from azra_api.billing.payments import HttpRequest
from azra_api.core.config import Settings

from .conftest import ApiHarness
from .test_rules import _set_admin

RZP_SECRET = "syn-razorpay-webhook-secret"  # noqa: S105 - SYNTHETIC TEST FIXTURE
STRIPE_SECRET = "whsec_synthetic"  # noqa: S105 - SYNTHETIC TEST FIXTURE
ADMIN = "/api/v1/admin/billing"


@pytest.fixture
def paid_harness(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> ApiHarness:
    return harness_factory(
        api_settings.model_copy(
            update={
                "razorpay_key_id": "rzp_test_synthetic",
                "razorpay_key_secret": SecretStr("syn-key-secret"),
                "razorpay_webhook_secret": SecretStr(RZP_SECRET),
                "stripe_secret_key": SecretStr("sk_test_synthetic"),
                "stripe_webhook_secret": SecretStr(STRIPE_SECRET),
            }
        )
    )


class FakeProvider:
    """Records outbound provider calls and answers like a payment-link API."""

    def __init__(self) -> None:
        self.calls: list[HttpRequest] = []

    def __call__(self, req: HttpRequest) -> tuple[int, bytes]:
        self.calls.append(req)
        if "razorpay" in req.url:
            return 200, json.dumps(
                {"id": "plink_SYN1", "short_url": "https://rzp.example/SYN1"}
            ).encode()
        return 200, json.dumps({"id": "cs_SYN1", "url": "https://stripe.example/SYN1"}).encode()


def setup(h: ApiHarness, settings: Settings, domain: str, country: str = "IN") -> dict[str, Any]:
    admin, _ = h.signup(f"admin@{domain}", "Azra Platform")
    _set_admin(settings, f"admin@{domain}")
    owner, me = h.signup(f"owner@{domain}", "Synthetic EPC", country=country)
    org = me["memberships"][0]["organization"]["id"]
    return {
        "admin": admin,
        "owner": owner,
        "org": org,
        "admin_invoices": f"{ADMIN}/organizations/{org}/invoices",
        "invoices": f"/api/v1/organizations/{org}/billing/invoices",
        "billing": f"/api/v1/organizations/{org}/billing",
    }


def invoice_body(**over: Any) -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — not Azra's prices or tax rate.
    return {
        "description": "Synthetic credit pack",
        "line_items": [
            {"description": "Project credits", "quantity": "10", "unit_price": "99.99"},
            {"description": "Onboarding", "quantity": "1", "unit_price": "0.10"},
        ],
        "tax_percent": "12.5",
        "tax_note": "Synthetic test rate",
        "credits_to_grant": 10,
        "due_date": "2099-01-01",
        **over,
    }


def issued_invoice(s: dict[str, Any], **over: Any) -> dict[str, Any]:
    draft = s["admin"].post(s["admin_invoices"], json=invoice_body(**over))
    assert draft.status_code == 201, draft.text
    issued = s["admin"].post(f"{ADMIN}/invoices/{draft.json()['id']}/issue")
    assert issued.status_code == 200, issued.text
    return issued.json()  # type: ignore[no-any-return]


def razorpay_post(
    h: ApiHarness, body: dict[str, Any], event_id: str, secret: str = RZP_SECRET
) -> Any:
    raw = json.dumps(body).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return h.new_client().client.post(
        "/api/v1/billing/webhooks/razorpay",
        content=raw,
        headers={
            "X-Razorpay-Signature": sig,
            "x-razorpay-event-id": event_id,
            "Content-Type": "application/json",
        },
    )


def stripe_post(h: ApiHarness, body: dict[str, Any], *, at: int | None = None) -> Any:
    raw = json.dumps(body).encode()
    t = str(at if at is not None else int(time.time()))
    sig = hmac.new(STRIPE_SECRET.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return h.new_client().client.post(
        "/api/v1/billing/webhooks/stripe",
        content=raw,
        headers={
            "Stripe-Signature": f"t={t},v1={sig},v0=ignored",
            "Content-Type": "application/json",
        },
    )


def rzp_paid(inv: dict[str, Any], *, amount: int, link: str = "plink_SYN1") -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — shaped like a Razorpay payment_link.paid event.
    return {
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {
                "entity": {
                    "id": link,
                    "status": "paid",
                    "amount": amount,
                    "currency": "INR",
                    "notes": {"azra_invoice_id": inv["id"]},
                }
            },
            "payment": {"entity": {"id": "pay_SYN1", "amount": amount, "currency": "INR"}},
        },
    }


def test_invoice_totals_issue_and_razorpay_payment(
    paid_harness: ApiHarness, api_settings: Settings
) -> None:
    h = paid_harness
    fake = FakeProvider()
    h.app.state.payment_http = fake
    s = setup(h, api_settings, "inv-rzp.example.com")

    # Owners don't see drafts; only Azra creates invoices.
    assert s["owner"].post(s["admin_invoices"], json=invoice_body()).status_code == 403
    draft = s["admin"].post(s["admin_invoices"], json=invoice_body()).json()
    # 10 x 99.99 = 999.90; + 0.10 = 1000.00; tax 12.5 % = 125.00.
    assert (draft["subtotal"], draft["tax"], draft["total"]) == ("1000.00", "125.00", "1125.00")
    assert draft["currency"] == "INR"
    assert draft["invoice_number"] is None
    assert s["owner"].get(s["invoices"]).json() == []
    no_source = invoice_body(tax_note="")
    assert s["admin"].post(s["admin_invoices"], json=no_source).status_code == 422

    inv = s["admin"].post(f"{ADMIN}/invoices/{draft['id']}/issue").json()
    assert inv["invoice_number"] == "AZ-PR-000001"
    assert inv["provider"] == "razorpay"
    assert inv["online_payment"] is True
    edit = s["admin"].put(f"{ADMIN}/invoices/{inv['id']}", json=invoice_body())
    assert edit.status_code == 409

    # The owner pays online; the link is created once and reused.
    pay = s["owner"].post(f"{s['invoices']}/{inv['id']}/pay")
    assert pay.status_code == 200, pay.text
    assert pay.json()["checkout_url"] == "https://rzp.example/SYN1"
    assert s["owner"].post(f"{s['invoices']}/{inv['id']}/pay").status_code == 200
    assert len(fake.calls) == 1
    sent = json.loads(fake.calls[0].body)
    assert sent["amount"] == 112500
    assert sent["currency"] == "INR"
    assert sent["reference_id"] == "AZ-PR-000001"
    assert sent["notes"] == {"azra_invoice_id": inv["id"]}

    # A wrong signature is refused and nothing is stored.
    forged = razorpay_post(h, rzp_paid(inv, amount=112500), "evt_SYN0", secret="wrong")  # noqa: S106
    assert forged.status_code == 400
    # A wrong amount is held for Azra to check.
    short = razorpay_post(h, rzp_paid(inv, amount=100), "evt_SYN1")
    assert short.json() == {"status": "needs_review"}
    # The matching payment marks the invoice paid and adds the credits once.
    ok = razorpay_post(h, rzp_paid(inv, amount=112500), "evt_SYN2")
    assert ok.json() == {"status": "processed"}
    again = razorpay_post(h, rzp_paid(inv, amount=112500), "evt_SYN2")
    assert again.status_code == 200
    assert again.json() == {"status": "processed"}
    other = razorpay_post(h, rzp_paid(inv, amount=112500), "evt_SYN3")
    assert other.json() == {"status": "ignored"}

    paid = s["owner"].get(s["invoices"]).json()[0]
    assert paid["status"] == "paid"
    assert paid["payment_reference"] == "pay_SYN1"
    billing = s["owner"].get(s["billing"]).json()
    assert billing["balance"] == 10
    assert billing["reconciliation"]["ok"] is True
    events = s["admin"].get(f"{ADMIN}/events").json()
    assert sorted(e["status"] for e in events) == ["ignored", "needs_review", "processed"]
    assert s["owner"].get(f"{ADMIN}/events").status_code == 403


def test_stripe_checkout_and_webhook(paid_harness: ApiHarness, api_settings: Settings) -> None:
    h = paid_harness
    fake = FakeProvider()
    h.app.state.payment_http = fake
    s = setup(h, api_settings, "inv-stripe.example.com", country="US")
    inv = issued_invoice(s, tax_percent="0", tax_note="", credits_to_grant=3)
    assert inv["currency"] == "USD"
    assert inv["provider"] == "stripe"
    assert s["owner"].post(f"{s['invoices']}/{inv['id']}/pay").status_code == 200
    form = fake.calls[0].body.decode()
    assert "line_items%5B0%5D%5Bprice_data%5D%5Bunit_amount%5D=100000" in form
    assert fake.calls[0].headers["Idempotency-Key"] == f"azra-checkout-{inv['id']}"

    session = {
        "id": "evt_SYN_STRIPE",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_SYN1",
                "payment_status": "paid",
                "amount_total": 100000,
                "currency": "usd",
                "metadata": {"azra_invoice_id": inv["id"]},
                "payment_intent": "pi_SYN1",
            }
        },
    }
    stale = stripe_post(h, session, at=int(time.time()) - 3600)
    assert stale.status_code == 400
    assert stripe_post(h, session).json() == {"status": "processed"}
    assert stripe_post(h, session).json() == {"status": "processed"}
    assert s["owner"].get(s["billing"]).json()["balance"] == 3
    other_type = {**session, "id": "evt_SYN_OTHER", "type": "customer.created"}
    assert stripe_post(h, other_type).json() == {"status": "ignored"}


def test_providers_off_until_configured(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness, api_settings, "inv-off.example.com")
    inv = issued_invoice(s)
    assert inv["provider"] == "manual"
    assert inv["online_payment"] is False
    pay = s["owner"].post(f"{s['invoices']}/{inv['id']}/pay")
    assert pay.status_code == 409
    assert "bank transfer" in pay.json()["detail"]
    off = harness.new_client().client.post("/api/v1/billing/webhooks/razorpay", content=b"{}")
    assert off.status_code == 404
    providers = s["admin"].get(f"{ADMIN}/payment-providers").json()
    assert providers == {"razorpay": False, "stripe": False}

    # Azra records a bank transfer; credits are added once; the invoice can't be paid twice.
    paid = s["admin"].post(
        f"{ADMIN}/invoices/{inv['id']}/mark-paid", json={"reference": "UTR-SYN-1"}
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    again = s["admin"].post(f"{ADMIN}/invoices/{inv['id']}/mark-paid", json={"reference": "X-2"})
    assert again.status_code == 409
    assert s["owner"].get(s["billing"]).json()["balance"] == 10

    # Voiding needs an issued, unpaid invoice; drafts are deleted instead.
    second = issued_invoice(s, credits_to_grant=0)
    void = s["admin"].post(f"{ADMIN}/invoices/{second['id']}/void", json={"reason": "Issued twice"})
    assert void.json()["status"] == "void"
    draft = s["admin"].post(s["admin_invoices"], json=invoice_body()).json()
    assert (
        s["admin"]
        .post(f"{ADMIN}/invoices/{draft['id']}/void", json={"reason": "Not needed"})
        .status_code
        == 409
    )
    assert s["admin"].delete(f"{ADMIN}/invoices/{draft['id']}").status_code == 204
    assert s["admin"].delete(f"{ADMIN}/invoices/{second['id']}").status_code == 409

    # Controlled export for the accountant.
    csv_text = s["admin"].get(f"{ADMIN}/invoices.csv").text
    assert "Not statutory tax invoices" in csv_text.splitlines()[0]
    assert "AZ-PR-000001" in csv_text
    assert "UTR-SYN-1" in csv_text
    assert "AZ-PR-000002" in csv_text
    assert s["owner"].get(f"{ADMIN}/invoices.csv").status_code == 403

    # Other organisations can't see or pay the invoice.
    other, _ = harness.signup("other@inv-off.example.com", "Other EPC")
    assert other.get(s["invoices"]).status_code == 404
    designer, _ = harness.invite_and_join(
        s["owner"], s["org"], "de@inv-off.example.com", "design_engineer"
    )
    assert designer.get(s["invoices"]).status_code == 403


def test_issued_invoices_and_events_are_locked(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness, api_settings, "inv-lock.example.com")
    inv = issued_invoice(s)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO billing_events (id, provider, event_id, event_type, "
                    "payload_sha256, summary, status, detail) VALUES (gen_random_uuid(), "
                    "'stripe', 'evt_SYN_LOCK', 't', 'x', '{}', 'ignored', '')"
                )
            )
        for sql in (
            "UPDATE invoices SET total = 1, subtotal = 1, tax = 0 WHERE id = :id",
            "DELETE FROM invoices WHERE id = :id",
            "UPDATE billing_events SET status = 'processed' WHERE event_id = 'evt_SYN_LOCK'",
            "DELETE FROM billing_events WHERE event_id = 'evt_SYN_LOCK'",
        ):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql), {"id": inv["id"]})
    finally:
        engine.dispose()


def test_blank_webhook_secret_keeps_provider_off(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    h = harness_factory(
        api_settings.model_copy(
            update={
                "stripe_secret_key": SecretStr("sk_test_synthetic"),
                "stripe_webhook_secret": SecretStr("  "),
                "razorpay_key_id": "rzp_test_synthetic",
                "razorpay_key_secret": SecretStr("syn-key-secret"),
                "razorpay_webhook_secret": SecretStr(""),
            }
        )
    )
    s = setup(h, api_settings, "inv-blank.example.com", country="US")
    inv = issued_invoice(s)
    assert inv["provider"] == "manual"
    assert inv["online_payment"] is False
    assert s["owner"].post(f"{s['invoices']}/{inv['id']}/pay").status_code == 409
    # A forged event signed with an empty key is not accepted.
    raw = b'{"id":"evt_forged","type":"checkout.session.completed"}'
    t = str(int(time.time()))
    sig = hmac.new(b"", t.encode() + b"." + raw, hashlib.sha256).hexdigest()
    forged = h.new_client().client.post(
        "/api/v1/billing/webhooks/stripe",
        content=raw,
        headers={"Stripe-Signature": f"t={t},v1={sig}"},
    )
    assert forged.status_code == 404
    rzp = h.new_client().client.post("/api/v1/billing/webhooks/razorpay", content=b"{}")
    assert rzp.status_code == 404
    assert s["admin"].get(f"{ADMIN}/payment-providers").json() == {
        "razorpay": False,
        "stripe": False,
    }


def test_signature_helpers() -> None:
    body = b'{"x":1}'
    sig = hmac.new(b"k", body, hashlib.sha256).hexdigest()
    payments.verify_razorpay(body, sig, "k")
    with pytest.raises(payments.SignatureError):
        payments.verify_razorpay(body, None, "k")
    signed = hmac.new(b"k", b"100." + body, hashlib.sha256).hexdigest()
    payments.verify_stripe(body, f"t=100,v1=bad,v1={signed}", "k", now=150, tolerance=300)
    with pytest.raises(payments.SignatureError):
        payments.verify_stripe(body, f"t=100,v0={signed}", "k", now=150, tolerance=300)
    with pytest.raises(payments.SignatureError):
        payments.verify_stripe(body, f"t=100,v1={signed}", "k", now=150, tolerance=0)
    assert payments.minor_units(Decimal("1125.00")) == 112500
