import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { CableTable, Revision, RevisionSummary, RunDetail } from "../api/equipment";
import { makeProject, PID } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const proj = `/api/v1/organizations/${ORG_ID}/projects/${PID}`;
const revs = `${proj}/design-revisions`;
const tables = `/api/v1/organizations/${ORG_ID}/equipment/cable-tables`;

// SYNTHETIC TEST FIXTURE — not design data. Values are invented placeholders.
function makeTable(overrides: Partial<CableTable> = {}): CableTable {
  return {
    id: "t-1",
    name: "Synthetic table",
    country_code: "IN",
    source_reference: "SYNTHETIC — no real source",
    conductor_material: "copper",
    insulation: "synthetic",
    conductor_temp_rating_c: "90",
    installation_method: "synthetic method",
    verification_status: "unverified",
    row_count: 1,
    archived: false,
    ampacity_basis: "",
    resistance_basis: "",
    notes: null,
    source_file_id: null,
    source_filename: null,
    verification_note: null,
    verified_by: null,
    verified_at: null,
    copied_from_id: null,
    editable: true,
    rows: [
      {
        id: "row-4",
        size_label: "4 mm²",
        area_mm2: "4",
        base_ampacity_a: "30",
        resistance_ohm_per_km: "5",
        reactance_ohm_per_km: null,
      },
    ],
    warnings: ["Not verified against the source document — results are WARNING at best."],
    created_by: null,
    created_at: "2026-12-04T00:00:00Z",
    ...overrides,
  };
}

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
    equipment_count: 0,
    created_by: null,
    created_at: "2026-12-04T00:00:00Z",
    superseded_at: null,
    editable: true,
    configuration: {
      target_dc_capacity_kw: null,
      target_ac_capacity_kw: null,
      phase_type: "not_specified",
      ac_voltage_v: null,
      frequency_hz: null,
      design_min_cell_temp_c: null,
      design_max_cell_temp_c: null,
      temperature_source: null,
      design_notes: null,
    },
    equipment: [],
    strings: [],
    cable_runs: [],
    warnings: [],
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

// SYNTHETIC TEST FIXTURE — not design data.
function makeCableRun(): RunDetail {
  return {
    id: "run-c",
    design_revision_id: "r-0",
    revision_code: "R0",
    module_key: "cables",
    calculation_version: "1.0.0",
    engine_version: "0.1.0",
    git_commit: "abcdef1234567890",
    status: "completed",
    status_counts: { "NOT CHECKED": 2 },
    jurisdiction_status: "unverified",
    worksheet_label: "Engineering worksheet — jurisdiction compliance not verified",
    rule_pack_id: null,
    rule_pack_version: null,
    input_sha256: "f".repeat(64),
    inputs_changed_since: false,
    created_by: null,
    created_at: "2026-12-04T00:00:00Z",
    input_snapshot: {},
    provenance: {
      revision_code: "R0",
      cable_tables: [],
      cable_runs: {
        C1: {
          id: "c-1",
          circuit_kind: "dc_string",
          from: "String 1",
          to: "Inverter",
          design_current_basis: "SYNTHETIC basis",
        },
      },
      rule_pack: null,
    },
    output: {
      module_key: "cables",
      calculation_version: "1.0.0",
      values: [],
      checks: [
        {
          key: "ampacity",
          label: "Corrected ampacity ≥ design current",
          scope: "cable:C1",
          status: "NOT CHECKED",
          explanation: "Not checked: ampacity data unavailable — engineer selection required.",
          value: null,
          limit: null,
          unit: "A",
          missing: ["cable table"],
          rule_ids: [],
        },
      ],
      warnings: [],
      unresolved_inputs: ["cable table"],
    },
    warnings: [],
    errors: [],
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("Cable runs on the design page", () => {
  it("adds a cable run with a derating factor, sending empty numbers as null", async () => {
    const r0 = makeRevision();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${tables}`]: () => json([makeTable()]),
      [`GET ${tables}/t-1`]: () => json(makeTable()),
      [`POST ${revs}/r-0/cable-runs`]: () => json(r0, 201),
    });
    renderApp(`/projects/${PID}/design`);
    const card = await screen.findByRole("region", { name: "Cable runs" });
    expect(within(card).getByText("No cable runs defined yet.")).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Add cable run" }));
    await userEvent.type(within(card).getByLabelText("Tag"), "C1");
    await userEvent.type(within(card).getByLabelText("One-way length (m)"), "50");
    await userEvent.type(within(card).getByLabelText("Design current (A)"), "10");
    // DC has no power factor field.
    expect(within(card).queryByLabelText("Power factor")).not.toBeInTheDocument();
    await userEvent.selectOptions(await within(card).findByLabelText("Cable table"), "t-1");
    await userEvent.selectOptions(await within(card).findByLabelText("Conductor size"), "row-4");
    await userEvent.click(within(card).getByRole("button", { name: "Add derating factor" }));
    await userEvent.type(within(card).getByLabelText("Factor 1 name"), "Synthetic ambient");
    await userEvent.type(within(card).getByLabelText("Value"), "0.9");
    await userEvent.type(within(card).getByLabelText("Source"), "SYNTHETIC");
    await userEvent.click(within(card).getByRole("button", { name: "Add cable run" }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/cable-runs"))).toBe(true);
    });
    const body = calls.find((c) => c.method === "POST" && c.url.endsWith("/cable-runs"))?.body;
    expect(body).toMatchObject({
      tag: "C1",
      phase: "dc",
      one_way_length_m: "50",
      design_current_a: "10",
      nominal_voltage_v: null,
      power_factor: null,
      voltage_drop_limit_pct: null,
      cable_table_id: "t-1",
      cable_table_row_id: "row-4",
      derating_factors: [{ name: "Synthetic ambient", factor: "0.9", source: "SYNTHETIC" }],
    });
  });

  it("warns when no cable table exists for the project's country", async () => {
    const r0 = makeRevision();
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${tables}`]: () => json([]),
    });
    renderApp(`/projects/${PID}/design`);
    const card = await screen.findByRole("region", { name: "Cable runs" });
    await userEvent.click(within(card).getByRole("button", { name: "Add cable run" }));
    expect(
      await within(card).findByText(/No IN cable table has been entered yet/),
    ).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Enter a cable table" })).toHaveAttribute(
      "href",
      "/equipment/cable-tables",
    );
  });

  it("shows cable results in the cable panel only, with engineer-review wording", async () => {
    const run = makeCableRun();
    const r0 = makeRevision();
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET ${revs}/r-0/calculations`]: () => json([run]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${revs}/r-0/calculations/run-c`]: () => json(run),
    });
    renderApp(`/projects/${PID}/design`);
    const cable = await screen.findByRole("region", { name: "Cable calculation" });
    expect(
      await within(cable).findByText(/ampacity data unavailable — engineer selection required/),
    ).toBeInTheDocument();
    expect(within(cable).getByText("Cable run: C1")).toBeInTheDocument();
    expect(within(cable).getByText(/SYNTHETIC basis/)).toBeInTheDocument();
    const pv = screen.getByRole("region", { name: "PV string calculation" });
    expect(within(pv).getByText(/No calculation has been run/)).toBeInTheDocument();
  });
});

describe("Cable tables page", () => {
  it("creates a table with its source reference", async () => {
    let list: CableTable[] = [];
    const created = makeTable({ rows: [], row_count: 0 });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${tables}`]: () => json(list),
      [`POST ${tables}`]: () => {
        list = [created];
        return json(created, 201);
      },
      [`GET ${tables}/t-1`]: () => json(created),
    });
    renderApp("/equipment/cable-tables");
    expect(await screen.findByText("No cable tables yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "New cable table" }));
    const create = screen.getByRole("button", { name: "Create cable table" });
    expect(create).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Table name"), "Synthetic table");
    await userEvent.type(screen.getByLabelText("Source reference"), "SYNTHETIC");
    await userEvent.type(screen.getByLabelText("Insulation"), "synthetic");
    await userEvent.type(screen.getByLabelText("Installation method"), "synthetic method");
    await userEvent.click(create);
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST")).toBe(true);
    });
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
      name: "Synthetic table",
      country_code: "IN",
      source_reference: "SYNTHETIC",
      conductor_temp_rating_c: null,
    });
    expect(await screen.findByText(/No sizes in this table yet/)).toBeInTheDocument();
  });

  it("adds an AWG size and lets an engineer verify the table", async () => {
    let table = makeTable({ source_file_id: "f-1", source_filename: "src.pdf" });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${tables}`]: () => json([table]),
      [`GET ${tables}/t-1`]: () => json(table),
      [`POST ${tables}/t-1/rows`]: () => json(table, 201),
      [`POST ${tables}/t-1/verification`]: () => {
        table = { ...table, verification_status: "verified", editable: false, warnings: [] };
        return json(table);
      },
    });
    renderApp("/equipment/cable-tables");
    await userEvent.click(await screen.findByRole("button", { name: /Synthetic table/ }));
    expect(await screen.findByText(/results are WARNING at best/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Size label"), "10 AWG");
    await userEvent.selectOptions(screen.getByLabelText("Size given as"), "awg");
    await userEvent.type(screen.getByLabelText("AWG size"), "10");
    await userEvent.click(screen.getByRole("button", { name: "Add size" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("/rows"))).toBe(true);
    });
    expect(calls.find((c) => c.url.endsWith("/rows"))?.body).toEqual({
      size_label: "10 AWG",
      area_mm2: null,
      awg: "10",
      kcmil: null,
      base_ampacity_a: null,
      resistance_ohm_per_km: null,
      reactance_ohm_per_km: null,
    });
    await userEvent.click(screen.getByRole("button", { name: "Mark verified" }));
    expect(await screen.findByText(/verified and locked/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add size" })).not.toBeInTheDocument();
  });

  it("hides verification from roles that may not verify", async () => {
    const table = makeTable();
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${tables}`]: () => json([table]),
      [`GET ${tables}/t-1`]: () => json(table),
    });
    renderApp("/equipment/cable-tables");
    await userEvent.click(await screen.findByRole("button", { name: /Synthetic table/ }));
    expect(await screen.findByRole("button", { name: "Add size" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark verified" })).not.toBeInTheDocument();
  });

  it("imports tables from a file and reports they are unverified", async () => {
    let list: CableTable[] = [];
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${tables}`]: () => json(list),
      [`POST ${tables}/import`]: () => {
        list = [makeTable()];
        return json({ created: [makeTable()], source_file_id: "f-1" }, 201);
      },
    });
    renderApp("/equipment/cable-tables");
    await userEvent.click(await screen.findByRole("button", { name: "Import from file" }));
    const importButton = screen.getByRole("button", { name: "Import" });
    expect(importButton).toBeDisabled();
    await userEvent.upload(
      screen.getByLabelText("Tables file (.json)"),
      new File(['{"format":"azra-cable-tables/1","tables":[]}'], "t.json", {
        type: "application/json",
      }),
    );
    await userEvent.click(importButton);
    expect(await screen.findByText(/Imported 1 table, all/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/import"))).toBe(true);
    expect(await screen.findByRole("button", { name: /Synthetic table/ })).toBeInTheDocument();
  });
});
