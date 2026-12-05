import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { PortalQuote, ProjectQuotes, Quote, TaxRate } from "../api/quotes";
import { PID, makeProject } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not real tax rates, prices or customer data.
const base = `/api/v1/organizations/${ORG_ID}`;

const rate: TaxRate = {
  id: "t-1",
  code: "SYN-TAX",
  name: "Synthetic tax",
  country: "IN",
  rate_percent: "12.5",
  effective_from: "2026-01-01",
  effective_to: null,
  source_note: "Synthetic test rate",
  status: "active",
  created_by: null,
  created_at: "2026-12-01T00:00:00Z",
};

const quote = (over: Partial<Quote> = {}): Quote => ({
  id: "q-1",
  project_id: PID,
  project_number: "PRJ-0001",
  project_name: "Synthetic rooftop",
  client_name: "Synthetic Client Co",
  quote_number: "Q-0001",
  revision: 0,
  title: "Engineering package",
  scope_summary: "",
  deliverables: ["SLD"],
  assumptions: [],
  exclusions: ["Structural design"],
  line_items: [
    {
      description: "Design",
      quantity: "1",
      unit: "lot",
      unit_price: "1000.00",
      amount: "1000.00",
      tax_rate_id: "t-1",
      tax_code: "SYN-TAX",
      tax_name: "Synthetic tax",
      tax_rate_percent: "12.5",
      tax_amount: "125.00",
    },
  ],
  untaxed_lines: 0,
  currency: "INR",
  subtotal: "1000.00",
  tax: "125.00",
  total: "1125.00",
  credits_required: 1,
  valid_until: "2099-01-01",
  status: "draft",
  expired: false,
  sent_at: null,
  sent_by: null,
  decided_at: null,
  decided_by_name: null,
  decision_source: null,
  decision_comment: null,
  decision_statement: null,
  decision_reference: null,
  created_by: null,
  created_at: "2026-12-05T00:00:00Z",
  ...over,
});

const projectQuotes = (quotes: Quote[]): ProjectQuotes => ({
  quotes,
  tax_rates: [rate],
  credit_balance: 4,
  credits_per_project: 1,
  send_blockers: [],
});

const projectRoutes = {
  "GET /api/v1/auth/me": () => json(makeMe()),
  [`GET ${base}/projects/${PID}`]: () => json(makeProject()),
  "GET /api/v1/rules/packs": () => json([]),
  [`GET ${base}/projects/${PID}/activity`]: () => json([]),
  [`GET ${base}/projects/${PID}/files`]: () => json([]),
  [`GET ${base}/projects/${PID}/document-packages`]: () => json([]),
  [`GET ${base}/projects/${PID}/client-reviews`]: () =>
    json({
      client: null,
      client_user_count: 0,
      share_blockers: [],
      shareable_revisions: [],
      reviews: [],
      notice: "Shared for client review.",
    }),
};

beforeEach(() => {
  localStorage.clear();
});

describe("Project quotes", () => {
  it("drafts a quote with a tax rate and sends it", async () => {
    const calls = mockApi({
      ...projectRoutes,
      [`GET ${base}/projects/${PID}/quotes`]: () => json(projectQuotes([])),
      [`POST ${base}/projects/${PID}/quotes`]: () => json(projectQuotes([quote()]), 201),
      [`POST ${base}/projects/${PID}/quotes/q-1/send`]: () =>
        json(projectQuotes([quote({ status: "sent", sent_at: "2026-12-05T00:00:00Z" })])),
    });
    const user = userEvent.setup();
    renderApp(`/projects/${PID}`);
    expect(
      await screen.findByText(/uses 1 credit\(s\). Your organisation has 4./),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New quote" }));
    const form = screen.getByRole("form", { name: "New quote" });
    await user.type(within(form).getByLabelText("Quote title"), "Engineering package");
    await user.type(within(form).getByLabelText("Deliverables"), "SLD{enter}Cable schedule");
    const line = within(form).getByRole("group", { name: "Fee line 1" });
    await user.type(within(line).getByLabelText("Item"), "Design");
    await user.type(within(line).getByLabelText("Unit price"), "1000");
    await user.selectOptions(within(line).getByLabelText("Tax"), "t-1");
    await user.click(within(form).getByRole("button", { name: "Save draft" }));

    await waitFor(() => {
      expect(screen.getByText(/Q-0001 rev 0/)).toBeInTheDocument();
    });
    const created = calls.find((c) => c.method === "POST" && c.url.endsWith("/quotes"));
    expect(created?.body).toMatchObject({
      title: "Engineering package",
      deliverables: ["SLD", "Cable schedule"],
      credits_required: 1,
      line_items: [{ description: "Design", unit_price: "1000", tax_rate_id: "t-1" }],
    });

    await user.click(screen.getByRole("button", { name: "Show details" }));
    expect(screen.getByLabelText("Total of Engineering package")).toHaveTextContent("1,125.00");
    await user.click(screen.getByRole("button", { name: "Send to client" }));
    expect(await screen.findByText("Waiting for client")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record client decision" })).toBeInTheDocument();
  });

  it("is hidden from roles without quote access", async () => {
    mockApi({
      ...projectRoutes,
      "GET /api/v1/auth/me": () => json(makeMe("design_engineer", "Design Engineer")),
    });
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText("Deliverables")).toBeInTheDocument();
    expect(screen.queryByText("Quotes and scope")).not.toBeInTheDocument();
  });
});

describe("Client portal quotes", () => {
  const portalQuote = (over: Partial<PortalQuote> = {}): PortalQuote => {
    const q = quote({ status: "sent" });
    return {
      id: q.id,
      project_name: q.project_name,
      project_number: q.project_number,
      quote_number: q.quote_number,
      revision: q.revision,
      title: q.title,
      scope_summary: q.scope_summary,
      deliverables: q.deliverables,
      assumptions: q.assumptions,
      exclusions: q.exclusions,
      line_items: q.line_items,
      currency: q.currency,
      subtotal: q.subtotal,
      tax: q.tax,
      total: q.total,
      valid_until: q.valid_until,
      status: "sent",
      expired: false,
      sent_at: "2026-12-05T00:00:00Z",
      decided_at: null,
      decided_by_name: null,
      decision_comment: null,
      approve_statement:
        "Synthetic Client Co approves quote Q-0001 revision 0. This is a commercial approval only.",
      decline_statement: "Synthetic Client Co declines quote Q-0001 revision 0.",
      ...over,
    };
  };

  it("lets a client admin approve after confirming the statement", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_admin", "Client Admin")),
      [`GET ${base}/portal/projects`]: () => json([]),
      [`GET ${base}/portal/quotes`]: () => json([portalQuote()]),
      [`POST ${base}/portal/quotes/q-1/decision`]: () =>
        json([portalQuote({ status: "approved", decided_by_name: "Member" })]),
    });
    const user = userEvent.setup();
    renderApp("/portal");
    expect(await screen.findByText("Waiting for your decision")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "View quote" }));
    await user.click(screen.getByLabelText("Approve this quote"));
    const submit = screen.getByRole("button", { name: "Record decision" });
    expect(submit).toBeDisabled();
    await user.click(screen.getByLabelText(/commercial approval only/));
    await user.click(submit);
    expect(await screen.findByText("Approved by client")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      decision: "approved",
      comment: "",
      confirm_statement: true,
    });
  });

  it("does not offer a decision on an expired quote or to a viewer", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_viewer", "Client Viewer")),
      [`GET ${base}/portal/projects`]: () => json([]),
      [`GET ${base}/portal/quotes`]: () =>
        json([portalQuote(), portalQuote({ id: "q-2", quote_number: "Q-0002", expired: true })]),
    });
    const user = userEvent.setup();
    renderApp("/portal");
    expect(await screen.findByText("Expired")).toBeInTheDocument();
    const [first] = screen.getAllByRole("button", { name: "View quote" });
    if (first) await user.click(first);
    expect(screen.getByText(/Your client admin can approve/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Approve this quote")).not.toBeInTheDocument();
  });
});

describe("Quotes page", () => {
  it("lists quotes and adds a tax rate with its source", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/quotes`]: () =>
        json([
          {
            id: "q-1",
            project_id: PID,
            project_number: "PRJ-0001",
            project_name: "Synthetic rooftop",
            client_name: "Synthetic Client Co",
            quote_number: "Q-0001",
            revision: 0,
            title: "Engineering package",
            currency: "INR",
            total: "1125.00",
            valid_until: "2099-01-01",
            status: "approved",
            expired: false,
            created_at: "2026-12-05T00:00:00Z",
          },
        ]),
      [`GET ${base}/tax-rates`]: () => json([]),
      [`POST ${base}/tax-rates`]: () => json(rate, 201),
    });
    const user = userEvent.setup();
    renderApp("/quotes");
    expect(await screen.findByText("Approved by client")).toBeInTheDocument();
    expect(screen.getByText(/No tax rates yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add tax rate" }));
    const form = screen.getByRole("form", { name: "New tax rate" });
    await user.type(within(form).getByLabelText("Code"), "SYN-TAX");
    await user.type(within(form).getByLabelText("Name shown on quotes"), "Synthetic tax");
    await user.type(within(form).getByLabelText("Rate (%)"), "12.5");
    await user.type(within(form).getByLabelText("Source"), "Synthetic test rate");
    await user.click(within(form).getByRole("button", { name: "Save tax rate" }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST")).toBe(true);
    });
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
      code: "SYN-TAX",
      rate_percent: "12.5",
      source_note: "Synthetic test rate",
      country: "IN",
    });
  });
});
