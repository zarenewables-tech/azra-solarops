# ADR 0016: Quotes, client quote approval and tax rates

- Status: accepted
- Date: 2026-12-05
- Sprint: 9 (part 2)
- Blueprint: 7.3 ("sales/estimator creates scope and quote"), 20.7 (`quotes`), APP-26 (quotes
  and scope: deliverables, assumptions, exclusions, fee, credit requirement, validity and
  approval), API `POST /projects/{id}/quotes` and `POST /quotes/{id}/approve`, CLAUDE.md rule 16

## Context

The organisation quotes its client for the engineering work on a project and needs the client's
approval of scope and fee before work starts. Tax must not be hard-coded, and a quote the
client has seen must never change underneath them. A commercial approval must never read as an
engineering, permit or authority approval.

## Decision

- **Tax rates are the organisation's own data** (`tax_rates`): code, name, country (IN or US),
  rate in percent, effective window and a required source note (for example the notification
  or the accountant's confirmation). No rate ships with the software. A rate can't be edited or
  deleted (database trigger), only retired; a new rate is a new row. Admins manage them
  (`tax_rates.manage`).
- **Quotes** (`quotes`) belong to a project; numbered Q-0001, Q-0002 ... per organisation, with
  a revision number. Content: title, scope summary, deliverables, assumptions, exclusions, fee
  lines (description, quantity, unit, unit price, optional tax rate), credits required (shown
  to the team only), valid-until date. Currency is the project's currency.
- **Pricing is server-side Decimal.** Line amount = quantity × unit price, rounded half-up to 2
  decimals; line tax = amount × rate ÷ 100, rounded half-up to 2 decimals; totals are the sums.
  The rate must belong to the project's country pack and be in force on the save or send date
  (in the organisation's time zone). Each line stores a snapshot of the rate it used. A line
  with no rate shows "no tax applied". The rounding rule is a software convention for Azra's
  accountant to confirm; it is not a tax rule.
- **Workflow.** Draft (edit, delete) → sent (frozen by a database trigger; the client is
  emailed) → approved or declined by the client, or withdrawn by the team. Sending needs a
  client on the project, at least one fee line and a future valid-until date, and re-prices the
  lines so a retired rate stops the send. A sent quote past its valid-until date shows as
  expired and can't be approved. *Revise* copies a sent, declined or withdrawn quote into a new
  draft revision; a sent quote it replaces becomes *superseded*. Approved quotes are not
  revised: extra scope is a new quote.
- **Client approval.** Client admins approve or decline in the client portal after confirming
  a statement that says the approval is commercial only and not an engineering, permit,
  utility, DISCOM or authority approval. Declining needs a reason. Client viewers see quotes
  but can't decide. The team can instead record a decision received outside the software
  (purchase order, signed letter) with the client's name, the reference and a confirmation;
  the stored statement names who recorded it.
- **Permissions.** `quotes.read` and `quotes.manage`: owner, admin, sales/estimator, project
  manager. Clients see only their own company's non-draft quotes. Every action is in the
  project activity and audit log.
- **Credits.** Approving a quote charges nothing; credits are still used when the project
  starts engineering (ADR 0015). The quote card shows the plan's credit cost and the balance.

## Consequences

- Invoices and payment providers (part 3) can build on approved quotes.
- Azra (and each customer) must enter its tax rates before quotes show tax.
