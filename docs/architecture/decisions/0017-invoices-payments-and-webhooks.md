# ADR 0017: Invoices, payment providers and webhook idempotency

- Status: accepted
- Date: 2026-12-05
- Sprint: 9 (part 3)
- Blueprint: 20.7 (`invoices`, `billing_events`), 21 (idempotency keys for payment webhooks),
  Part K Sprint 9 (India gateway and US provider adapters, subject to merchant eligibility and
  current terms; webhook idempotency; tax/invoice integration or controlled invoice export)

## Context

Azra bills organisations for plans and credit packs in INR (India) or USD (US). Payments may
arrive online or by bank transfer. A payment must mark its invoice paid and add its credits
exactly once, even when a provider redelivers a webhook. The software must not pose as a GST or
sales-tax invoicing system, and no provider may be active without Azra's own keys.

## Decision

- **Invoices are Azra's payment requests**, not statutory tax invoices. Every screen and the
  export say the tax invoice comes from Azra's accounting system. Platform admins draft them
  (description, lines, tax percentage with a required source when tax is charged, project
  credits to add when paid, due date). Currency follows the organisation's registration
  country. Amounts are Decimal; line amounts and the tax are rounded half-up to 2 places.
- **Numbering** is assigned on issue (`AZ-PR-000001`, prefix configurable), under a database
  advisory lock, so drafts leave no gaps. Issued invoices are frozen by a trigger; only the
  payment link, the payment or voiding is recorded. Drafts can be deleted; issued invoices
  are voided with a reason.
- **Providers** (`billing/payments.py`): Razorpay payment links for INR, Stripe Checkout for
  USD. Each is off until its keys are set in the server settings; until then invoices show
  "pay by bank transfer" and Azra records the payment with a reference. Outbound calls go
  through an injectable HTTP callable (standard library), so tests never reach the network.
  The Stripe request carries an Idempotency-Key per invoice; a created link is reused.
- **Webhooks** (`POST /api/v1/billing/webhooks/razorpay|stripe`) need no session and are
  trusted only after verifying the signature over the raw body: Razorpay
  `X-Razorpay-Signature` (HMAC-SHA256 with the webhook secret); Stripe `Stripe-Signature`
  (`v1` HMAC-SHA256 of `t.body`, timestamp within a configurable tolerance, default 300 s).
  Bad signatures get 400 and nothing is stored. Unconfigured providers answer 404.
- **Idempotency.** `billing_events` has a unique (provider, event id) and is append-only; a
  redelivered event is answered from the stored record. The invoice row is locked while an
  event is matched. A payment is applied only when the invoice is issued, the payment link
  id, amount (minor units) and currency all match; anything else is stored as
  `needs_review` and shown to Azra. Paying adds the invoice's credits once (ledger key
  `invoice-paid:{invoice}`). Only the fields used are stored, never card or bank details.
- **Export.** Platform admins download a CSV of issued, paid and void invoices (optionally by
  issue date) for the accountant; text cells are guarded against spreadsheet formulas. Each
  export is audited.
- **Who.** Owners and admins (`billing.read`) see their organisation's issued invoices; only
  owners (`billing.manage`) start an online payment. Everything else is platform-admin only
  and audited.

## Consequences

- Azra must create merchant accounts (subject to eligibility), set the keys and webhook
  secrets, and register the webhook URLs before online payment works.
- Recurring card subscriptions are not automated; periods are renewed by Azra (ADR 0015) and
  invoiced here.
