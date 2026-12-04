import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Project, ProjectPage } from "../api/projects";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const base = `/api/v1/organizations/${ORG_ID}`;
const PID = "22222222-2222-4222-8222-222222222222";
const UNVERIFIED = "Engineering worksheet — jurisdiction compliance not verified";

// SYNTHETIC TEST FIXTURE — not design data
function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: PID,
    project_number: "PRJ-0001",
    name: "Synthetic Rooftop",
    client: null,
    project_type: "rooftop_pv",
    country_code: "IN",
    pm_surya_ghar_scheme: false,
    currency: "INR",
    unit_system: "metric",
    timezone: "Asia/Kolkata",
    address: null,
    city_county: null,
    district: null,
    state_region: null,
    postal_code: null,
    latitude: null,
    longitude: null,
    utility_or_discom: null,
    ahj_name: null,
    grid_connection: "not_specified",
    service_voltage_v: null,
    service_phase: "not_specified",
    frequency_hz: null,
    target_dc_capacity_kw: null,
    target_ac_capacity_kw: null,
    existing_service_notes: null,
    equipment_intake: {},
    status: "intake",
    priority: "normal",
    project_manager: null,
    due_date: null,
    permit_submission_date: null,
    wizard_step: 2,
    notes: null,
    authority: {
      country_code: "IN",
      india: { electrical_inspector_status: "not_determined" },
      us: null,
    },
    jurisdiction: {
      verified_status: "unverified",
      label: UNVERIFIED,
      message: "No verified state/DISCOM profile exists for this project.",
      acknowledged: false,
      acknowledged_by: null,
      acknowledged_at: null,
      acknowledgement_statement: "I understand that no verified jurisdiction profile exists.",
    },
    deliverables: [],
    intake: {
      policy_version: "test",
      ready_for_engineering: false,
      required_missing: 2,
      recommended_missing: 0,
      items: [
        {
          key: "client",
          label: "Client selected",
          level: "required",
          complete: false,
          hint: "Choose a client.",
        },
        {
          key: "jurisdiction",
          label: "Jurisdiction status reviewed",
          level: "required",
          complete: false,
          hint: "Acknowledge.",
        },
        { key: "due_date", label: "Due date", level: "recommended", complete: true, hint: "" },
      ],
    },
    created_by: { id: "u-1", full_name: "Asha Rao" },
    created_at: "2026-12-04T00:00:00Z",
    updated_at: "2026-12-04T00:00:00Z",
    ...overrides,
  };
}

const page = (items: ProjectPage["items"]): ProjectPage => ({
  items,
  total: items.length,
  limit: 25,
  offset: 0,
});

beforeEach(() => {
  localStorage.clear();
});

describe("Projects list", () => {
  it("shows projects, filters by status and links to the wizard", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/projects`]: () =>
        json(
          page([
            {
              id: PID,
              project_number: "PRJ-0001",
              name: "Synthetic Rooftop",
              client: { id: "c-1", company_name: "Acme Synthetic" },
              project_type: "rooftop_pv",
              country_code: "IN",
              state_region: "Delhi",
              city_county: "New Delhi",
              status: "intake",
              priority: "normal",
              target_dc_capacity_kw: "12.5",
              target_ac_capacity_kw: null,
              project_manager: null,
              due_date: null,
              wizard_step: 2,
              updated_at: "2026-12-04T00:00:00Z",
            },
          ]),
        ),
    });
    renderApp("/projects");
    expect(await screen.findByRole("link", { name: "PRJ-0001" })).toHaveAttribute(
      "href",
      `/projects/${PID}`,
    );
    expect(screen.getByText("Acme Synthetic")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New project" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Export CSV" }).getAttribute("href")).toContain(
      "/projects/export.csv",
    );

    await userEvent.selectOptions(screen.getByLabelText("Status"), "on_hold");
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("status=on_hold"))).toBe(true);
    });
  });

  it("shows an empty state and hides New project without permission", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${base}/projects`]: () => json(page([])),
    });
    renderApp("/projects");
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "New project" })).not.toBeInTheDocument();
  });

  it("shows an error state", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/projects`]: () =>
        json({ detail: "Your role does not allow this action." }, 403),
    });
    renderApp("/projects");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your role does not allow this action.",
    );
  });
});

describe("Project page", () => {
  const routes = (project: Project) => ({
    "GET /api/v1/auth/me": () => json(makeMe()),
    [`GET ${base}/projects/${PID}`]: () => json(project),
    [`GET ${base}/projects/${PID}/activity`]: () =>
      json([
        {
          id: "e-1",
          event_type: "project.created",
          summary: "Project PRJ-0001 created (IN country pack)",
          actor: { id: "u-1", full_name: "Asha Rao" },
          details: {},
          created_at: "2026-12-04T00:00:00Z",
        },
      ]),
    [`GET ${base}/projects/${PID}/files`]: () => json([]),
  });

  it("always shows the unverified-jurisdiction label and never a compliant badge", async () => {
    const acknowledged = makeProject({
      jurisdiction: {
        ...makeProject().jurisdiction,
        acknowledged: true,
        acknowledged_by: { id: "u-1", full_name: "Asha Rao" },
        acknowledged_at: "2026-12-04T00:00:00Z",
      },
    });
    const calls = mockApi({
      ...routes(makeProject()),
      [`POST ${base}/projects/${PID}/authority/acknowledge-unverified`]: () => json(acknowledged),
    });
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText(UNVERIFIED)).toBeInTheDocument();
    expect(screen.queryByText(/compliant/i)).not.toBeInTheDocument();
    expect(
      await screen.findByText("Project PRJ-0001 created (IN country pack)"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("2 required items missing. You can save and come back at any time."),
    ).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "I acknowledge (engineering review)" }),
    );
    expect(await screen.findByText(/Acknowledged by Asha Rao/)).toBeInTheDocument();
    // Acknowledging does not remove the label.
    expect(screen.getByText(UNVERIFIED)).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/acknowledge-unverified"))?.body).toEqual({
      confirm: true,
    });
  });

  it("does not offer approval or delivery statuses and shows gate errors", async () => {
    mockApi({
      ...routes(makeProject()),
      [`POST ${base}/projects/${PID}/status`]: () =>
        json(
          {
            detail: {
              message: "Intake is incomplete. Complete the required items first.",
              missing: ["Client selected"],
            },
          },
          409,
        ),
    });
    renderApp(`/projects/${PID}`);
    const select = await screen.findByLabelText("Change status to");
    const values = within(select)
      .getAllByRole("option")
      .map((o) => (o as HTMLOptionElement).value);
    expect(values).not.toContain("approved_for_issue");
    expect(values).not.toContain("delivered");
    expect(values).not.toContain("intake");

    await userEvent.selectOptions(select, "ready_for_engineering");
    await userEvent.click(screen.getByRole("button", { name: "Update status" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Missing: Client selected.");
  });

  it("shows US authority fields for a US project", async () => {
    mockApi(
      routes(
        makeProject({
          country_code: "US",
          authority: {
            country_code: "US",
            india: null,
            us: {
              adopted_nec_edition: "entered-by-team",
              adopted_code_source: "AHJ page",
              pe_stamp_status: "required",
            },
          },
        }),
      ),
    );
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText("US authority details")).toBeInTheDocument();
    expect(screen.getByText("entered-by-team")).toBeInTheDocument();
    expect(screen.queryByText("India authority details")).not.toBeInTheDocument();
  });
});

describe("New project wizard", () => {
  it("suggests country defaults and creates a draft", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/clients`]: () => json([]),
      [`GET ${base}/members`]: () => json([]),
      [`POST ${base}/projects`]: () => json(makeProject({ country_code: "US" }), 201),
      [`PATCH ${base}/projects/${PID}`]: () => json(makeProject({ country_code: "US" })),
      [`GET ${base}/projects/${PID}`]: () => json(makeProject({ country_code: "US" })),
    });
    renderApp("/projects/new");
    await userEvent.type(await screen.findByLabelText("Project name"), "Synthetic US");
    await userEvent.selectOptions(screen.getByLabelText("Country pack"), "US");
    expect(screen.getByLabelText("Currency")).toHaveValue("USD");
    expect(screen.queryByText(/PM Surya Ghar/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create draft and continue" }));

    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/projects"))).toBe(true);
    });
    const created = calls.find((c) => c.method === "POST" && c.url.endsWith("/projects"));
    expect(created?.body).toMatchObject({
      name: "Synthetic US",
      country_code: "US",
      currency: "USD",
      unit_system: "imperial",
      pm_surya_ghar_scheme: false,
    });
    expect(await screen.findByText("Step 2: Location and authority")).toBeInTheDocument();
    expect(screen.getByLabelText("NEC edition adopted by this AHJ")).toBeInTheDocument();
    expect(screen.queryByLabelText("DISCOM / distribution licensee")).not.toBeInTheDocument();
  });

  it("shows India fields on step 2 for an India project", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/projects/${PID}`]: () => json(makeProject()),
    });
    renderApp(`/projects/${PID}/edit?step=2`);
    expect(await screen.findByLabelText("DISCOM / distribution licensee")).toBeInTheDocument();
    expect(screen.getByLabelText("Metering arrangement")).toHaveValue("not_determined");
    expect(screen.queryByLabelText("NEC edition adopted by this AHJ")).not.toBeInTheDocument();
    expect(screen.getByText(UNVERIFIED)).toBeInTheDocument();
  });
});

describe("Clients", () => {
  it("adds a client with a primary contact", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/clients`]: () => json([]),
      [`POST ${base}/clients`]: () => json({ id: "c-1" }, 201),
    });
    renderApp("/clients");
    expect(await screen.findByText(/No clients yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add client" }));
    await userEvent.type(screen.getByLabelText("Company name"), "Acme Synthetic");
    await userEvent.type(screen.getByLabelText("Name"), "Priya");
    await userEvent.click(screen.getByRole("button", { name: "Save client" }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
        company_name: "Acme Synthetic",
        contacts: [{ name: "Priya", is_primary: true }],
      });
    });
  });
});
