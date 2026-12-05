# ADR 0015: Plans, subscriptions and the project-credit ledger

- Status: accepted
- Date: 2026-12-05
- Sprint: 9 (part 1)
- Blueprint: 20.7 (billing tables), 28 (plans and credits), APP-27 (billing and usage),
  CLAUDE.md rule 16 (no hard-coded prices, limits or tax rules)

## Context

Azra sells the platform by plan and by project credits, separately in India (INR) and the US
(USD). Prices, included seats and credits change over time and must never be code. A customer
must be able to see every credit movement, and a credit must never be charged twice.

## Decision

- **Plan catalogue is data.** `plans` is a global table managed by Azra platform admins: plan
  code + version, market (IN or US), currency (INR for IN, USD for US), billing interval, base
  price (decimal, never float), whether the price includes tax, included seats and credits,
  credits per project and per out-of-scope revision, feature limits, and an effective window.
  Status `draft` → `active` → `retired`. A draft can be edited; once offered a plan is frozen by
  a database trigger (only `active` → `retired` is allowed). A price change is a new version of
  the same code. No price, tax rate or limit is shipped in code or migrations. Tax is not
  calculated in this part; the plan only states whether its price includes tax.
- **Subscriptions.** One live subscription per organisation (partial unique index). Provider is
  `manual` (Azra bills outside the software) until payment adapters arrive in part 3. The plan's
  market must match the organisation's registration country and the start date must fall in
  the plan's effective window. Starting and renewing a period grants the plan's included
  credits, once per period (idempotency key `plan-grant:{subscription}:{period_start}`).
  The organisation keeps the plan version it was given.
- **Ledger.** `credit_ledger_entries` is append-only (database trigger refuses update and
  delete). Each entry has a sequential number, event type (plan grant, purchase, adjustment,
  project charge, revision charge, refund), a non-zero delta, the balance after (never
  negative), project/revision/subscription references, an optional provider reference and an
  idempotency key unique per organisation. Entries are posted under a row lock on the
  organisation, so concurrent charges can't both spend the last credit. Corrections and refunds
  are new entries.
- **When credits are charged.**
  - When a project first moves to *engineering in progress* (key `project-charge:{project}`),
    so moving back and forth never charges again. The status change records the credits used.
  - When a new design revision is marked *outside the original scope* (key
    `revision-charge:{revision}`).
  - Nothing is charged when the organisation has no live plan, or the plan charges 0.
  - Not enough credits → 409 with a plain message; the status change or revision is not made.
- **Refunds** credit back one project or revision charge once (key `refund:{entry}`).
- **Reconciliation** re-adds every entry and checks the running balances, entry numbers and
  that no charge key repeats. The owner's billing page shows the result; a mismatch is shown as
  an error, never hidden.
- **Who sees what.** `billing.read` (owner, admin) sees the organisation's plan, balance and
  ledger. Only platform admins manage plans, start/renew/cancel subscriptions, record credits
  and refund. Every admin action is audited.
- **Project status gates now follow sign-offs.** *Approved for issue* needs the latest
  revision approved (or issued) by an approving engineer; *delivered* needs it issued with a
  ready issue package. The project page offers every status and the API explains any refusal.

## Consequences

- Quotes (part 2) and payment providers, webhooks and invoices (part 3) build on this ledger.
- Azra must enter its real plans and prices in the admin screen before charging starts; until
  then nothing is charged.
