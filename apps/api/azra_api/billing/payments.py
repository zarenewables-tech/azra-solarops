"""Payment provider adapters: Razorpay (India) and Stripe (US) (ADR 0017).

Each adapter is switched off until its keys are configured. Webhooks are trusted only after
their signature is verified against the raw request body:

- Razorpay: ``X-Razorpay-Signature`` = hex HMAC-SHA256 of the raw body with the webhook secret;
  ``x-razorpay-event-id`` identifies the event.
- Stripe: ``Stripe-Signature`` = ``t=<unix>,v1=<hex>,...``; v1 = HMAC-SHA256 of
  ``"<t>.<raw body>"`` with the endpoint secret; only ``v1`` entries count, and a timestamp
  outside the tolerance is refused.

Outbound calls go through ``Http``, a small callable, so tests never reach the network.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import SecretStr

from azra_api.billing.models import PaymentProvider
from azra_api.core.config import Settings

RAZORPAY_API = "https://api.razorpay.com/v1"
STRIPE_API = "https://api.stripe.com/v1"
TIMEOUT_SECONDS = 20


class PaymentError(Exception):
    """A provider refused or could not be reached. The message is safe to show."""


class SignatureError(Exception):
    """A webhook failed signature verification."""


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes


Http = Callable[[HttpRequest], tuple[int, bytes]]


def urllib_http(req: HttpRequest) -> tuple[int, bytes]:  # pragma: no cover - real network
    request = urllib.request.Request(  # noqa: S310 - fixed https provider URLs
        req.url, data=req.body, headers=req.headers, method=req.method
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()
    except OSError as exc:
        raise PaymentError("The payment provider could not be reached. Try again.") from exc


def provider_for(currency: str) -> PaymentProvider:
    """India invoices (INR) use Razorpay; US invoices (USD) use Stripe."""
    return PaymentProvider.RAZORPAY if currency == "INR" else PaymentProvider.STRIPE


def secret_value(secret: SecretStr | None) -> str | None:
    """A configured secret, or None when it is missing or blank (never an empty HMAC key)."""
    if secret is None:
        return None
    value = secret.get_secret_value().strip()
    return value or None


def webhook_secret(settings: Settings, provider: PaymentProvider) -> str | None:
    if provider == PaymentProvider.RAZORPAY:
        return secret_value(settings.razorpay_webhook_secret)
    if provider == PaymentProvider.STRIPE:
        return secret_value(settings.stripe_webhook_secret)
    return None


def configured(settings: Settings, provider: PaymentProvider) -> bool:
    """Online payment is offered only when the API keys and the webhook secret are all set,
    so every payment taken can be confirmed by a verified webhook."""
    if webhook_secret(settings, provider) is None:
        return False
    if provider == PaymentProvider.RAZORPAY:
        return bool(
            (settings.razorpay_key_id or "").strip() and secret_value(settings.razorpay_key_secret)
        )
    if provider == PaymentProvider.STRIPE:
        return secret_value(settings.stripe_secret_key) is not None
    return False


def minor_units(amount: Decimal) -> int:
    """INR and USD both have 2 decimal places: paise and cents."""
    return int((amount * 100).to_integral_value())


@dataclass(frozen=True)
class Checkout:
    checkout_id: str
    url: str


def create_checkout(
    settings: Settings,
    http: Http,
    *,
    provider: PaymentProvider,
    invoice_id: str,
    invoice_number: str,
    description: str,
    currency: str,
    total: Decimal,
    return_url: str,
) -> Checkout:
    amount = minor_units(total)
    if provider == PaymentProvider.RAZORPAY:
        key_id = settings.razorpay_key_id or ""
        secret = (
            settings.razorpay_key_secret.get_secret_value() if settings.razorpay_key_secret else ""
        )
        auth = base64.b64encode(f"{key_id}:{secret}".encode()).decode()
        body = json.dumps(
            {
                "amount": amount,
                "currency": currency,
                "reference_id": invoice_number[:40],
                "description": description[:2048],
                "notes": {"azra_invoice_id": invoice_id},
                "callback_url": return_url,
                "callback_method": "get",
            }
        ).encode()
        status, raw = http(
            HttpRequest(
                "POST",
                f"{RAZORPAY_API}/payment_links",
                {"Authorization": f"Basic {auth}", "Content-Type": "application/json"},
                body,
            )
        )
        data = _json(raw)
        if status >= 300 or not data.get("id") or not data.get("short_url"):
            raise PaymentError(_provider_message("Razorpay", data))
        return Checkout(str(data["id"]), str(data["short_url"]))
    if provider == PaymentProvider.STRIPE:
        secret = secret_value(settings.stripe_secret_key) or ""
        form = urllib.parse.urlencode(
            {
                "mode": "payment",
                "success_url": return_url,
                "cancel_url": return_url,
                "client_reference_id": invoice_id,
                "metadata[azra_invoice_id]": invoice_id,
                "metadata[invoice_number]": invoice_number,
                "line_items[0][quantity]": "1",
                "line_items[0][price_data][currency]": currency.lower(),
                "line_items[0][price_data][unit_amount]": str(amount),
                "line_items[0][price_data][product_data][name]": f"{invoice_number} {description}"[
                    :250
                ],
            }
        ).encode()
        status, raw = http(
            HttpRequest(
                "POST",
                f"{STRIPE_API}/checkout/sessions",
                {
                    "Authorization": f"Bearer {secret}",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Idempotency-Key": f"azra-checkout-{invoice_id}",
                },
                form,
            )
        )
        data = _json(raw)
        if status >= 300 or not data.get("id") or not data.get("url"):
            raise PaymentError(_provider_message("Stripe", data))
        return Checkout(str(data["id"]), str(data["url"]))
    raise PaymentError("Online payment is not available for this invoice.")


def _json(raw: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _provider_message(name: str, data: dict[str, Any]) -> str:
    error = data.get("error")
    detail = error.get("description") or error.get("message") if isinstance(error, dict) else None
    suffix = f": {str(detail)[:200]}" if detail else "."
    return f"{name} could not create the payment link{suffix}"


# ---- Webhook verification -----------------------------------------------------------------


def verify_razorpay(body: bytes, signature: str | None, secret: str) -> None:
    if not signature:
        raise SignatureError("Missing signature.")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.strip()):
        raise SignatureError("Signature does not match.")


def verify_stripe(
    body: bytes, header: str | None, secret: str, *, now: int, tolerance: int
) -> None:
    if not header:
        raise SignatureError("Missing signature.")
    timestamp: str | None = None
    signatures: list[str] = []
    for item in header.split(","):
        key, _, value = item.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not timestamp.isdigit() or not signatures:
        raise SignatureError("Malformed signature header.")
    signed = timestamp.encode() + b"." + body
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in signatures):
        raise SignatureError("Signature does not match.")
    if tolerance <= 0 or abs(now - int(timestamp)) > tolerance:
        raise SignatureError("Signature timestamp is outside the allowed window.")


# ---- Webhook parsing ----------------------------------------------------------------------


@dataclass(frozen=True)
class ParsedEvent:
    event_type: str
    paid: bool  # True for a completed payment the platform acts on
    invoice_id: str | None = None
    checkout_id: str | None = None
    amount_minor: int | None = None
    currency: str | None = None
    payment_reference: str | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "invoice_id": self.invoice_id,
            "checkout_id": self.checkout_id,
            "amount_minor": self.amount_minor,
            "currency": self.currency,
            "payment_reference": self.payment_reference,
        }


def _get(data: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def parse_razorpay(payload: dict[str, Any]) -> ParsedEvent:
    event_type = str(payload.get("event") or "unknown")[:80]
    if event_type != "payment_link.paid":
        return ParsedEvent(event_type, paid=False)
    link = _get(payload, "payload", "payment_link", "entity") or {}
    payment = _get(payload, "payload", "payment", "entity") or {}
    amount = payment.get("amount", link.get("amount_paid"))
    return ParsedEvent(
        event_type,
        paid=link.get("status") == "paid",
        invoice_id=_get(link, "notes", "azra_invoice_id"),
        checkout_id=link.get("id"),
        amount_minor=int(amount) if isinstance(amount, int) else None,
        currency=str(payment.get("currency") or link.get("currency") or "").upper() or None,
        payment_reference=payment.get("id"),
    )


def parse_stripe(payload: dict[str, Any]) -> ParsedEvent:
    event_type = str(payload.get("type") or "unknown")[:80]
    if event_type not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return ParsedEvent(event_type, paid=False)
    session = _get(payload, "data", "object") or {}
    amount = session.get("amount_total")
    return ParsedEvent(
        event_type,
        paid=session.get("payment_status") == "paid",
        invoice_id=_get(session, "metadata", "azra_invoice_id")
        or session.get("client_reference_id"),
        checkout_id=session.get("id"),
        amount_minor=int(amount) if isinstance(amount, int) else None,
        currency=str(session.get("currency") or "").upper() or None,
        payment_reference=session.get("payment_intent") or session.get("id"),
    )
