import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Billing, Plan } from "../api/billing";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not real prices or customer data.
const plan: Plan = {
  id: "p-1",
  plan_code: "starter",
  version: 1,
  status: "active",
  market_country: "IN",
  name: "Starter",
  description: "",
  billing_interval: "month",
  base_price: "1000.00",
  currency: "INR",
  price_includes_tax: false,
  included_seats: 3,
  included_credits: 5,
  credits_per_project: 1,
  credits_per_revision: 1,
  effective_from: "2026-01-01",
  effective_to: null,
  feature_limits: {},
  created_at: "2026-12-01T00:00:00Z",
};

// SYNTHETIC TEST FIXTURE
function billing(over: Partial<Billing> = {}): Billing {
  return {
    organization_id: ORG_ID,
    organization_name: "Sunrise EPC",
    registration_country: "IN",
    subscription: {
      id: "s-1",
      plan,
      provider: "manual",
      status: "active",
      period_start: "2026-12-01",
      period_end: "2027-01-01",
      cancel_at_period_end: false,
      cancelled_at: null,
    },
    balance: 4,
    charging: "Moving a project to engineering in progress uses 1 credit.",
    entries: [
      {
        id: "e-1",
        entry_number: 1,
        event_type: "plan_grant",
        credit_delta: 5,
        balance_after: 5,
        description: "Starter credits",
        project_id: null,
        project_number: null,
        revision_code: null,
        provider_reference: null,
        created_by: null,
        created_at: "2026-12-01T00:00:00Z",
        refunded: false,
      },
      {
        id: "e-2",
        entry_number: 2,
        event_type: "project_charge",
        credit_delta: -1,
        balance_after: 4,
        description: "Project PRJ-1 started engineering",
        project_id: "pr-1",
        project_number: "PRJ-1",
        revision_code: null,
        provider_reference: null,
        created_by: null,
        created_at: "2026-12-02T00:00:00Z",
        refunded: false,
      },
    ],
    has_more_entries: false,
    reconciliation: { ok: true, entries: 2, total_delta: 4, balance: 4, problems: [] },
    ...over,
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("Billing page", () => {
  it("shows the plan, balance and every ledger entry", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET /api/v1/organizations/${ORG_ID}/billing/invoices`]: () => json([]),
      [`GET /api/v1/organizations/${ORG_ID}/billing`]: () => json(billing()),
    });
    renderApp("/billing");
    expect(await screen.findByLabelText("Credit balance")).toHaveTextContent("4");
    expect(screen.getByText("Starter")).toBeInTheDocument();
    expect(screen.getByText(/plus applicable tax/)).toBeInTheDocument();
    expect(screen.getByText("Project started engineering")).toBeInTheDocument();
    expect(screen.getByText(/2 entries add up to the balance of 4/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Refund/ })).not.toBeInTheDocument();
  });

  it("loads older ledger entries on request", async () => {
    const all = billing().entries;
    const [grant, charge] = all;
    if (!grant || !charge) throw new Error("fixture");
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET /api/v1/organizations/${ORG_ID}/billing/invoices`]: () => json([]),
      [`GET /api/v1/organizations/${ORG_ID}/billing`]: () =>
        json(billing({ entries: [charge], has_more_entries: true })),
      [`GET /api/v1/organizations/${ORG_ID}/billing/ledger`]: () =>
        json({ entries: [grant], has_more: false }),
    });
    const user = userEvent.setup();
    renderApp("/billing");
    expect(await screen.findByText("Project started engineering")).toBeInTheDocument();
    expect(screen.queryByText("Included with plan")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show older entries" }));
    expect(await screen.findByText("Included with plan")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show older entries" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/billing/ledger?before=2"))).toBe(true);
  });

  it("warns loudly when the ledger does not add up", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET /api/v1/organizations/${ORG_ID}/billing/invoices`]: () => json([]),
      [`GET /api/v1/organizations/${ORG_ID}/billing`]: () =>
        json(
          billing({
            subscription: null,
            reconciliation: {
              ok: false,
              entries: 2,
              total_delta: 4,
              balance: 3,
              problems: ["Entry 2 balance does not follow entry 1."],
            },
          }),
        ),
    });
    renderApp("/billing");
    expect(await screen.findByText(/does not add up/)).toBeInTheDocument();
    expect(screen.getByText("Entry 2 balance does not follow entry 1.")).toBeInTheDocument();
    expect(screen.getByText("No plan is set up.")).toBeInTheDocument();
  });

  it("is not offered to engineers without billing access", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("design_engineer", "Design Engineer")),
      "GET /api/v1/organizations/11111111-1111-4111-8111-111111111111/projects": () => json([]),
    });
    renderApp("/billing");
    await waitFor(() => {
      expect(screen.queryByRole("link", { name: "Billing" })).not.toBeInTheDocument();
    });
  });
});

// SYNTHETIC TEST FIXTURE — not Azra's prices or a real invoice.
const invoice = {
  id: "inv-1",
  organization_id: ORG_ID,
  organization_name: "Sunrise EPC",
  invoice_number: "AZ-PR-000001",
  description: "Credit pack",
  line_items: [{ description: "Credits", quantity: "10", unit_price: "100.00", amount: "1000.00" }],
  currency: "INR",
  subtotal: "1000.00",
  tax_percent: "12.5",
  tax_note: "Synthetic rate",
  tax: "125.00",
  total: "1125.00",
  credits_to_grant: 10,
  status: "issued",
  issued_at: "2026-12-05T00:00:00Z",
  due_date: "2099-01-01",
  provider: "razorpay",
  online_payment: true,
  checkout_url: null,
  paid_at: null,
  payment_reference: null,
  voided_at: null,
  void_reason: null,
  created_at: "2026-12-05T00:00:00Z",
};

describe("Invoices", () => {
  it("lets the owner pay an issued invoice online", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET /api/v1/organizations/${ORG_ID}/billing`]: () => json(billing()),
      [`GET /api/v1/organizations/${ORG_ID}/billing/invoices`]: () => json([invoice]),
      [`POST /api/v1/organizations/${ORG_ID}/billing/invoices/inv-1/pay`]: () =>
        json({ checkout_url: "https://rzp.example/SYN1" }),
    });
    const user = userEvent.setup();
    renderApp("/billing");
    expect(await screen.findByText("Waiting for payment")).toBeInTheDocument();
    expect(
      screen.getAllByText(/tax invoice is issued from Azra's accounting system/).length,
    ).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /Pay .*1,125.00 online/ }));
    await waitFor(() => {
      expect(assign).toHaveBeenCalledWith("https://rzp.example/SYN1");
    });
    expect(calls.some((c) => c.method === "POST")).toBe(true);
    vi.unstubAllGlobals();
  });

  it("tells an admin without online payment to pay by bank transfer", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("org_admin", "Organisation Admin")),
      [`GET /api/v1/organizations/${ORG_ID}/billing`]: () => json(billing()),
      [`GET /api/v1/organizations/${ORG_ID}/billing/invoices`]: () =>
        json([{ ...invoice, online_payment: false, provider: "manual" }]),
    });
    renderApp("/billing");
    expect(await screen.findByText(/Pay by bank transfer/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /online/ })).not.toBeInTheDocument();
  });
});

describe("Azra billing admin page", () => {
  const admin = () => {
    const me = makeMe();
    me.user.is_platform_admin = true;
    return me;
  };

  it("records a bank payment against an issued invoice", async () => {
    const me = makeMe();
    me.user.is_platform_admin = true;
    const adminBase = `/api/v1/admin/billing/organizations/${ORG_ID}`;
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(me),
      "GET /api/v1/billing/plans": () => json([]),
      "GET /api/v1/admin/billing/payment-providers": () => json({ razorpay: false, stripe: false }),
      "GET /api/v1/admin/billing/events": () => json([]),
      "GET /api/v1/admin/billing/organizations": () =>
        json([
          {
            organization_id: ORG_ID,
            organization_name: "Sunrise EPC",
            registration_country: "IN",
            plan_name: null,
            subscription_status: null,
            balance: 0,
          },
        ]),
      [`GET ${adminBase}`]: () => json(billing({ subscription: null })),
      [`GET ${adminBase}/invoices`]: () => json([{ ...invoice, online_payment: false }]),
      "POST /api/v1/admin/billing/invoices/inv-1/mark-paid": () =>
        json({ ...invoice, status: "paid" }),
    });
    const user = userEvent.setup();
    renderApp("/admin/billing");
    expect(await screen.findByText(/Razorpay \(India\): not set up/)).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText("Organisation"), ORG_ID);
    await user.click(await screen.findByRole("button", { name: "Record payment" }));
    await user.type(screen.getByLabelText("Bank or payment reference"), "UTR-SYN-1");
    await user.click(screen.getByRole("button", { name: "Mark paid" }));
    await waitFor(() => {
      expect(calls.find((c) => c.url.endsWith("/mark-paid"))?.body).toEqual({
        reference: "UTR-SYN-1",
      });
    });
  });

  it("refuses non-administrators", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json(makeMe()) });
    renderApp("/admin/billing");
    expect(await screen.findByText("Platform administrators only.")).toBeInTheDocument();
  });

  it("offers a draft plan, records credits with a request key and refunds a charge", async () => {
    const draft = { ...plan, id: "p-2", plan_code: "pro", name: "Pro", status: "draft" as const };
    const adminBase = `/api/v1/admin/billing/organizations/${ORG_ID}`;
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/billing/plans": () => json([plan, draft]),
      "GET /api/v1/admin/billing/payment-providers": () => json({ razorpay: false, stripe: false }),
      "GET /api/v1/admin/billing/events": () => json([]),
      [`GET ${adminBase}/invoices`]: () => json([]),
      "POST /api/v1/billing/plans/p-2/publish": () => json({ ...draft, status: "active" }),
      "GET /api/v1/admin/billing/organizations": () =>
        json([
          {
            organization_id: ORG_ID,
            organization_name: "Sunrise EPC",
            registration_country: "IN",
            plan_name: "Starter",
            subscription_status: "active",
            balance: 4,
          },
        ]),
      [`GET ${adminBase}`]: () => json(billing()),
      [`POST ${adminBase}/credits`]: () => json(billing({ balance: 14 })),
      [`POST ${adminBase}/credits/e-2/refund`]: () => json(billing({ balance: 15 })),
    });
    const user = userEvent.setup();
    renderApp("/admin/billing");

    await user.click(await screen.findByRole("button", { name: "Offer Pro" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("/plans/p-2/publish"))).toBe(true);
    });

    await user.selectOptions(await screen.findByLabelText("Organisation"), ORG_ID);
    const form = await screen.findByRole("form", { name: "Add or correct credits" });
    const amount = within(form).getByLabelText("Credits (+ or −)");
    await user.clear(amount);
    await user.type(amount, "10");
    await user.type(within(form).getByLabelText("Reason"), "Bought 10 credits");
    await user.type(within(form).getByLabelText("Payment or invoice reference"), "INV-1");
    await user.click(within(form).getByRole("button", { name: "Record credits" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Credit balance")).toHaveTextContent("14");
    });
    const credit = calls.find((c) => c.url.endsWith("/credits"));
    expect(credit?.body).toMatchObject({
      event_type: "purchase",
      credit_delta: 10,
      provider_reference: "INV-1",
    });
    expect((credit?.body as { idempotency_key: string }).idempotency_key).toMatch(/\w{8}-/);

    expect(screen.queryByRole("button", { name: "Refund entry 1" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refund entry 2" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Credit balance")).toHaveTextContent("15");
    });
  });
});
