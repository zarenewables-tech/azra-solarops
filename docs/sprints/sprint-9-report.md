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
