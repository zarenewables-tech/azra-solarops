import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Revision, RevisionSummary } from "../api/equipment";
import { makeProject, PID, UNVERIFIED } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const proj = `/api/v1/organizations/${ORG_ID}/projects/${PID}`;
const revs = `${proj}/design-revisions`;

// SYNTHETIC TEST FIXTURE — not design data.
function makeRevision(overrides: Partial<Revision> = {}): Revision {
  return {
    id: "r-0",
    revision_code: "R0",
    revision_number: 0,
    status: "draft",
    revision_reason: "Initial design",
    change_source: "initial",
    supersedes_revision_id: null,
    equipment_count: 1,
    created_by: { id: "u-1", full_name: "Asha Rao" },
    created_at: "2026-12-04T00:00:00Z",
    superseded_at: null,
    editable: true,
    configuration: {
      target_dc_capacity_kw: "10",
      target_ac_capacity_kw: null,
      phase_type: "three_phase",
      ac_voltage_v: null,
      frequency_hz: null,
      design_min_cell_temp_c: null,
      design_max_cell_temp_c: null,
      temperature_source: null,
      design_notes: null,
    },
    equipment: [
      {
        id: "s-1",
        equipment_model_id: null,
        equipment_type: "inverter",
        manufacturer: "Synthetic Power",
        model: "SYN-INV",
        datasheet_revision: "",
        specifications: {},
        datasheet_file_id: null,
        source_type: "customer_supplied",
        verified_status: "unverified",
        missing_fields: ["rated_ac_power_w"],
        quantity: 1,
        tag: "INV-1",
        notes: null,
        created_at: "2026-12-04T00:00:00Z",
      },
    ],
    warnings: [{ code: "no_design_temperatures", message: "Design temperatures are not entered." }],
    ...overrides,
  };
}

function summaryOf(r: Revision): RevisionSummary {
  return {
    id: r.id,
    revision_code: r.revision_code,
    revision_number: r.revision_number,
    status: r.status,
    revision_reason: r.revision_reason,
    change_source: r.change_source,
    supersedes_revision_id: r.supersedes_revision_id,
    equipment_count: r.equipment_count,
    created_by: r.created_by,
    created_at: r.created_at,
    superseded_at: r.superseded_at,
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("Design page", () => {
  it("offers to start R0 when there is no revision", async () => {
    const r0 = makeRevision();
    let list: RevisionSummary[] = [];
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json(list),
      [`POST ${revs}`]: () => {
        list = [summaryOf(r0)];
        return json(r0, 201);
      },
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
    });
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(new RegExp(UNVERIFIED))).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Start R0" }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/design-revisions"))).toBe(
        true,
      );
    });
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toEqual({ revision_reason: "Initial design", change_source: "initial" });
    expect(await screen.findByText("Engineer review required")).toBeInTheDocument();
    expect(screen.getByText("Design temperatures are not entered.")).toBeInTheDocument();
  });

  it("shows equipment snapshots with source, verification and missing ratings", async () => {
    const r0 = makeRevision();
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
    });
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText("INV-1: Synthetic Power SYN-INV")).toBeInTheDocument();
    expect(screen.getByText("Customer supplied")).toBeInTheDocument();
    expect(screen.getByText(/Missing ratings: Rated AC power \(W\)/)).toBeInTheDocument();
    expect(screen.getByLabelText("Target DC capacity (kW)")).toHaveValue("10");
  });

  it("makes a locked revision read-only", async () => {
    const r0 = makeRevision({ status: "superseded", editable: false });
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
    });
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/This revision is locked/)).toBeInTheDocument();
    expect(screen.getByLabelText("Target DC capacity (kW)")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save configuration" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(screen.getByText(/No revision is open for editing/)).toBeInTheDocument();
  });

  it("is view-only for roles without design.edit", async () => {
    const r0 = makeRevision();
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
    });
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/You can view but not edit/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New revision" })).not.toBeInTheDocument();
  });
});
