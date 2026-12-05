# Sprint 9 report — Quotes, subscriptions and credits

Blueprint: Part K Sprint 9; sections 20.7, 28, APP-26, APP-27.
Done-criterion: *credits are charged once, reconciled and visible to the organisation owner.*

# Part 1 — Plans, subscriptions and the project-credit ledger

Design: ADR 0015. Status: **part 1 done in software.** Quotes and approval (part 2) and payment
providers, webhooks and invoices (part 3) follow.

## What works

- **Plans and credits (Azra)** admin page: create draft plans for India (INR) or the US (USD),
  offer and retire them. Offered plans can't change; a price change is a new version.
- Azra starts, renews and cancels an organisation's plan, records bought credits (with a
  payment reference) and corrections, and refunds a charge. Every action is audited.
- **Billing** page for owners and admins: plan, price (with or without tax), current period,
  credit balance, what uses credits, and the full credit history with a reconciliation check.
- Credits are charged once when a project starts engineering and once for each revision
  marked outside the original scope. Not enough credits is refused with a plain message.
- Project status *approved for issue* and *delivered* now follow the engineering sign-offs and
  the issued package.

## Migration

`20261205_0014_plans_subscriptions_and_credit_ledger` — `plans`, `subscriptions`,
`credit_ledger_entries`, `design_revisions.outside_original_scope`, triggers freezing offered
plans and making the ledger append-only. Upgrade → downgrade → upgrade checked.

## Tests (actual results)

- `uv run pytest -q`: 308 passed, 1 skipped (no Azra-signed golden cases yet).
- `npx vitest run`: 80 passed (12 files), including `billing.test.tsx`.
- ruff, ruff format, mypy strict, ESLint, Prettier and TypeScript: clean.

## Needs Azra

- Real plan names, prices, seats and credits per plan, for India and the US. Nothing is charged
  until Azra offers a plan and starts it for an organisation.
- Whether listed prices include GST (India) or sales tax (US).

# Part 2 — Quotes and client quote approval

Design: ADR 0016. Status: **part 2 done in software.**

## What works

- **Quotes and scope** card on each project (owner, admin, sales/estimator, project manager):
  draft a quote with scope, deliverables, assumptions, exclusions, fee lines, tax, project
  credits needed and validity; send it, withdraw it, revise it, or record a client decision
  received by purchase order or letter.
- **Client portal**: client admins see quotes sent to their company and approve or decline
  them with a confirmation statement; client viewers can read them.
- **Quotes page**: every quote of the organisation, and the organisation's **tax rates** with
  their source and dates. No tax rate is built in.
- Sent quotes and tax rates can't be changed in the database; changes are new revisions or
  new rates. Expired quotes can't be approved.

## Migration

`20261205_0015_tax_rates_and_quotes` — `tax_rates`, `quotes`, triggers freezing sent quotes
and tax rates. Upgrade → downgrade → upgrade checked.

## Needs Azra

- Azra's GST rate(s) and their source, entered under Quotes → Tax rates; US sales-tax treatment
  if Azra quotes US clients.
- Confirmation that per-line rounding (half-up to 2 decimals) matches Azra's invoicing.

# Part 3 — Invoices, payment providers and webhooks

Design: ADR 0017. Status: **part 3 done in software; online payment waits for Azra's
provider accounts and keys.**

## What works

- Azra drafts, issues, voids and records bank payments for invoices on the **Plans & credits
  (Azra)** page. Paying an invoice adds its project credits once.
- Owners see their invoices on **Billing** and pay online when a provider is set up
  (Razorpay for India, Stripe for the US); otherwise the page says to pay by bank transfer.
- Provider webhooks are signature-checked, recorded once per event, and only a payment that
  matches the invoice's payment link, amount and currency marks it paid. Others are listed for
  Azra to check.
- CSV export of issued invoices for Azra's accountant. Invoices are payment requests, not tax
  invoices.

## Migration

`20261205_0016_invoices_and_billing_events` — `invoices`, `billing_events`, triggers freezing
issued invoices and keeping events append-only. Upgrade → downgrade → upgrade checked.

## Needs Azra

- Razorpay and Stripe merchant accounts (subject to their eligibility rules), API keys and
  webhook secrets in the server settings, and the webhook URLs registered with each provider.
- The invoice number prefix Azra wants, and confirmation that tax invoices stay in Azra's
  accounting system.

# Sprint 9 checklist

- [x] Market-aware plan catalogue (part 1)
- [x] Quote and approval workflow (part 2)
- [x] Project-credit ledger (part 1)
- [x] India and US payment provider adapters, switched off until configured (part 3)
- [x] Webhook idempotency (part 3)
- [x] Controlled invoice export (part 3)

Done-criterion met in software: credits are charged once, reconciled and visible to the
organisation owner. Recommended next: Sprint 10 (dashboards, monitoring, production hardening).
