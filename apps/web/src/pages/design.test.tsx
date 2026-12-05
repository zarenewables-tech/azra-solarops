import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { DocumentPackage, IssueState, PackageSummary } from "../api/documents";
import type { Revision, RevisionSummary, RunDetail } from "../api/equipment";
import type { Review, ReviewState } from "../api/reviews";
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
    strings: [],
    cable_runs: [],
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
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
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
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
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
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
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
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
    });
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/You can view but not edit/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New revision" })).not.toBeInTheDocument();
  });
});

// SYNTHETIC TEST FIXTURE — not design data.
function makeRun(overrides: Partial<RunDetail> = {}): RunDetail {
  return {
    id: "run-1",
    design_revision_id: "r-0",
    revision_code: "R0",
    module_key: "pv_strings",
    calculation_version: "1.0.0",
    engine_version: "0.1.0",
    git_commit: "unknown",
    status: "completed",
    status_counts: { PASS: 1, FAIL: 1, WARNING: 0, "NOT CHECKED": 1, "NOT APPLICABLE": 0 },
    jurisdiction_status: "unverified",
    worksheet_label: UNVERIFIED,
    rule_pack_id: null,
    rule_pack_version: null,
    input_sha256: "a".repeat(64),
    inputs_changed_since: false,
    created_by: { id: "u-1", full_name: "Asha Rao" },
    created_at: "2026-12-04T00:00:00Z",
    input_snapshot: { t_cell_min_c: "-5" },
    provenance: {
      revision_code: "R0",
      temperatures: { source: "Synthetic source" },
      equipment: [],
      rule_pack: null,
    },
    output: {
      module_key: "pv_strings",
      calculation_version: "1.0.0",
      values: [
        {
          key: "voc_cold",
          label: "Open-circuit voltage at minimum cell temperature (Voc,cold)",
          value: "43.6",
          unit: "V",
          scope: "module:Synthetic module",
          formula: "Voc_STC × [1 + beta_Voc × (T_cell_min − 25 °C)]",
          missing: [],
        },
        {
          key: "vmp_hot",
          label: "Voltage at maximum power, maximum cell temperature (Vmp,hot)",
          value: null,
          unit: "V",
          scope: "module:Synthetic module",
          formula: "",
          missing: ["temp_coeff_vmp_pct_per_c"],
        },
      ],
      checks: [
        {
          key: "string_voc_cold_vs_inverter_max_dc",
          label: "String Voc,cold vs inverter maximum DC input voltage",
          scope: "string:s1 (Synthetic inverter MPPT 1)",
          status: "FAIL",
          explanation: "610.4 V ≤ 600 V: outside the limit.",
          value: "610.4",
          limit: "600",
          unit: "V",
          missing: [],
          rule_ids: [],
        },
        {
          key: "mppt_operating_current",
          label: "MPPT operating current vs inverter maximum input current",
          scope: "mppt:Synthetic inverter MPPT 1",
          status: "NOT CHECKED",
          explanation: "Not checked: needs a rule pack design factor.",
          value: "9",
          limit: "20",
          unit: "A",
          missing: ["rule pack design factor"],
          rule_ids: [],
        },
      ],
      warnings: ["No country/jurisdiction rule pack is active."],
      unresolved_inputs: ["temp_coeff_vmp_pct_per_c"],
    },
    warnings: [],
    errors: [],
    ...overrides,
  };
}

describe("Calculations on the design page", () => {
  it("runs a calculation and shows statuses, missing inputs and the worksheet label", async () => {
    const r0 = makeRevision();
    const run = makeRun();
    let runs: RunDetail[] = [];
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET ${revs}/r-0/calculations`]: () => json(runs),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`POST ${revs}/r-0/calculations/pv-strings`]: () => {
        runs = [run];
        return json(run, 201);
      },
      [`GET ${revs}/r-0/calculations/run-1`]: () => json(run),
      [`POST ${revs}/r-0/calculations/run-1/reproduce`]: () =>
        json({
          run_id: "run-1",
          reproduced: true,
          calculation_version_at_run: "1.0.0",
          calculation_version_now: "1.0.0",
          engine_version_at_run: "0.1.0",
          engine_version_now: "0.1.0",
          differences: [],
        }),
    });
    renderApp(`/projects/${PID}/design`);
    const pv = await screen.findByRole("region", { name: "PV string calculation" });
    expect(await within(pv).findByText(/No calculation has been run/)).toBeInTheDocument();
    // The cable panel lists only cable runs, so it stays empty.
    const cablePanel = screen.getByRole("region", { name: "Cable calculation" });
    await userEvent.click(within(pv).getByRole("button", { name: "Run calculation" }));
    expect(await screen.findByText("610.4 V ≤ 600 V: outside the limit.")).toBeInTheDocument();
    expect(screen.getByText(/A PASS is a calculation check only/)).toBeInTheDocument();
    expect(
      screen.getByText(/Not calculated — missing temp_coeff_vmp_pct_per_c/),
    ).toBeInTheDocument();
    expect(screen.getByText(/unresolved inputs/)).toBeInTheDocument();
    expect(screen.getAllByText("NOT CHECKED").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Check reproducibility" }));
    expect(await screen.findByText(/identical results/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/pv-strings"))).toBe(true);
    expect(within(cablePanel).getByText(/No calculation has been run/)).toBeInTheDocument();
  });

  it("warns when inputs changed since the stored run and hides Run without permission", async () => {
    const r0 = makeRevision();
    const run = makeRun({ inputs_changed_since: true });
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET ${revs}/r-0/calculations`]: () => json([run]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${revs}/r-0/calculations/run-1`]: () => json(run),
    });
    renderApp(`/projects/${PID}/design`);
    expect(
      await screen.findByText(/Inputs have changed since this calculation/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Run calculation" })).not.toBeInTheDocument();
  });

  it("adds a string group to a draft revision", async () => {
    const [base] = makeRevision().equipment;
    if (!base) throw new Error("fixture has no equipment");
    const inverter = { ...base, id: "s-inv" };
    const module = {
      ...base,
      id: "s-mod",
      equipment_type: "module" as const,
      manufacturer: "Synthetic Solar",
      model: "SYN-M",
      tag: null,
    };
    const r0 = makeRevision({ equipment: [inverter, module] });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`POST ${revs}/r-0/strings`]: () => json(r0, 201),
    });
    renderApp(`/projects/${PID}/design`);
    await userEvent.type(await screen.findByLabelText("Modules per string"), "12");
    await userEvent.click(screen.getByRole("button", { name: "Add strings" }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/strings"))).toBe(true);
    });
    expect(calls.find((c) => c.url.endsWith("/strings"))?.body).toEqual({
      inverter_snapshot_id: "s-inv",
      module_snapshot_id: "s-mod",
      mppt_number: 1,
      modules_per_string: 12,
      parallel_string_count: 1,
    });
  });
});

describe("Draft document package", () => {
  // SYNTHETIC TEST FIXTURE — not design data.
  const summary: PackageSummary = {
    id: "pkg-1",
    package_number: 1,
    design_revision_id: "rev-1",
    revision_code: "R0",
    status: "ready",
    package_kind: "draft",
    issue_purpose: null,
    issue_purpose_label: null,
    issued_by: null,
    source_package_number: null,
    document_count: 2,
    notices: [
      UNVERIFIED,
      "No rule pack is selected: checks that need jurisdiction values are NOT CHECKED.",
    ],
    generated_by: { id: "u-1", full_name: "Asha Rao" },
    created_at: "2026-12-05T00:00:00Z",
    generated_at: "2026-12-05T00:00:05Z",
    failure_message: null,
    job: null,
  };
  const pkg: DocumentPackage = {
    ...summary,
    input_sha256: "b".repeat(64),
    document_engine_version: "1.0.0",
    template_version: "1.0.0",
    git_commit: "abc",
    documents: [
      {
        id: "d-1",
        document_type: "package_index",
        title: "Document package index",
        document_number: "PRJ-0001-IDX",
        revision_code: "R0",
        issue_status: "draft",
        template_version: "1.0.0",
        file_id: "f-1",
        csv_file_id: null,
        dxf_file_id: null,
        svg_file_id: null,
        sha256: "c".repeat(64),
        approved_by: null,
        approved_at: null,
      },
      {
        id: "d-2",
        document_type: "string_schedule",
        title: "String schedule",
        document_number: "PRJ-0001-STS",
        revision_code: "R0",
        issue_status: "draft",
        template_version: "1.0.0",
        file_id: "f-2",
        csv_file_id: "f-3",
        dxf_file_id: null,
        svg_file_id: null,
        sha256: "d".repeat(64),
        approved_by: null,
        approved_at: null,
      },
      {
        id: "d-3",
        document_type: "single_line_diagram",
        title: "Single-line diagram (template)",
        document_number: "PRJ-0001-SLD",
        revision_code: "R0",
        issue_status: "draft",
        template_version: "1.0.0",
        file_id: "f-4",
        csv_file_id: null,
        dxf_file_id: "f-5",
        svg_file_id: "f-6",
        sha256: "e".repeat(64),
        approved_by: null,
        approved_at: null,
      },
    ],
  };

  function routes(list: () => PackageSummary[], extra: Record<string, () => Response> = {}) {
    const r0 = makeRevision();
    return {
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json(list()),
      [`GET ${revs}/r-0/document-packages/pkg-1`]: () => json(pkg),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      ...extra,
    };
  }

  it("generates a draft package and lists its documents with every notice", async () => {
    let list: PackageSummary[] = [];
    const calls = mockApi(
      routes(() => list, {
        [`POST ${revs}/r-0/document-packages`]: () => {
          list = [summary];
          return json(pkg, 202);
        },
      }),
    );
    renderApp(`/projects/${PID}/design`);
    expect(
      await screen.findByText("No packages have been generated for this revision."),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Generate draft package" }));
    expect(await screen.findByText("PRJ-0001-STS")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/document-packages"))).toBe(
      true,
    );
    const card = screen.getByRole("heading", { name: "Document packages" }).closest("section");
    if (!card) throw new Error("no card");
    const scope = within(card);
    expect(scope.getByText("Before relying on this package")).toBeInTheDocument();
    expect(scope.getByText(UNVERIFIED)).toBeInTheDocument();
    expect(scope.getAllByText("Draft · not approved")).toHaveLength(3);
    expect(scope.getByText("DXF").closest("a")).toHaveAttribute(
      "href",
      `${proj}/files/f-5/download`,
    );
    expect(scope.getByRole("img", { name: /Template single-line diagram/ })).toHaveAttribute(
      "src",
      `${proj}/files/f-6/download`,
    );
    expect(scope.getByText("CSV").closest("a")).toHaveAttribute(
      "href",
      `${proj}/files/f-3/download`,
    );
    expect(scope.getByText(/are not DWG files/)).toBeInTheDocument();
  });

  it("explains a failed package", async () => {
    const failed: PackageSummary = {
      ...summary,
      status: "failed",
      notices: [],
      failure_message: "The document worker could not be reached. Try again in a few minutes.",
    };
    mockApi(
      routes(() => [failed], {
        [`GET ${revs}/r-0/document-packages/pkg-1`]: () =>
          json({ ...pkg, ...failed, documents: [] }),
      }),
    );
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/could not be reached/)).toBeInTheDocument();
    expect(screen.getByText(/Nothing was issued/)).toBeInTheDocument();
  });

  it("hides the generate button without permission", async () => {
    const me = makeMe("cad_designer", "CAD Designer");
    const membership = me.memberships[0];
    if (!membership) throw new Error("no membership");
    membership.permissions = membership.permissions.filter((p) => p !== "documents.generate");
    mockApi({ ...routes(() => []), "GET /api/v1/auth/me": () => json(me) });
    renderApp(`/projects/${PID}/design`);
    expect(
      await screen.findByText("No packages have been generated for this revision."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Generate draft package" }),
    ).not.toBeInTheDocument();
  });
});

describe("Internal QA review", () => {
  // SYNTHETIC TEST FIXTURE — not design data.
  const statement =
    "I have checked revision R0 as shown in draft package 1 and record this decision under my own name. This is an internal engineering review record. It is not a permit, interconnection or authority approval, and it does not issue documents to the client.";
  const base: ReviewState = {
    revision_id: "r-0",
    revision_code: "R0",
    revision_status: "draft",
    approved_by: null,
    approved_at: null,
    reviews: [],
    findings: [],
    open_findings: 0,
    submit_blockers: [],
    check_blockers: ["No review is waiting for the checker."],
    approval_blockers: ["The independent check has not been signed yet."],
    check_statement: statement,
    approval_statement: statement,
  };
  const review: Review = {
    id: "rv-1",
    review_number: 1,
    status: "in_check",
    submitted_by: { id: "u-9", full_name: "Dev Designer" },
    submitted_at: "2026-12-05T00:00:00Z",
    submission_note: "Ready for check",
    document_package_id: "pkg-1",
    package_number: 1,
    content_sha256: "a".repeat(64),
    template_name: "Baseline QA checklist (blueprint 19.4)",
    template_version: 1,
    items: [
      {
        id: "i-1",
        position: 1,
        item_key: "project_inputs",
        title: "Project inputs complete and consistent",
        guidance: "",
        result: "NOT CHECKED",
        note: "",
        evidence_file_id: null,
        checked_by: null,
        checked_at: null,
      },
    ],
    signoffs: [],
    closed_at: null,
  };

  function routes(state: () => ReviewState, extra: Record<string, () => Response> = {}) {
    const r0 = makeRevision();
    return {
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${revs}/r-0/review`]: () => json(state()),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET /api/v1/organizations/${ORG_ID}/members`]: () => json([]),
      ...extra,
    };
  }

  function card() {
    const c = screen.getByRole("heading", { name: "Internal QA review" }).closest("section");
    if (!c) throw new Error("no card");
    return within(c);
  }

  it("explains why a revision can't be submitted yet", async () => {
    const blocked = {
      ...base,
      submit_blockers: [
        "Generate a draft document package first: reviewers sign against a package.",
      ],
    };
    mockApi(routes(() => blocked));
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/Generate a draft document package first/)).toBeInTheDocument();
    expect(card().getByRole("button", { name: "Submit for review" })).toBeDisabled();
    expect(
      card().getByText(/not a permit, interconnection or authority approval/),
    ).toBeInTheDocument();
  });

  it("submits a revision for review", async () => {
    let state: ReviewState = base;
    const calls = mockApi(
      routes(() => state, {
        [`POST ${revs}/r-0/review/submit`]: () => {
          state = { ...base, revision_status: "in_review", reviews: [review] };
          return json(state, 201);
        },
      }),
    );
    renderApp(`/projects/${PID}/design`);
    await userEvent.type(await screen.findByLabelText("Note for the checker"), "Ready for check");
    await userEvent.click(card().getByRole("button", { name: "Submit for review" }));
    expect(await screen.findByText("Waiting for checker")).toBeInTheDocument();
    const post = calls.find((c) => c.url.endsWith("/review/submit"));
    expect(post?.body).toEqual({ note: "Ready for check" });
    // The owner is not a checker: no checklist controls and no sign-off form.
    expect(card().queryByRole("button", { name: "Sign check" })).not.toBeInTheDocument();
    expect(card().getByText(/Project inputs complete and consistent/)).toBeInTheDocument();
  });

  it("lets a checker record results and sign only after confirming the statement", async () => {
    const me = makeMe("qa_checker", "QA / Checker Engineer");
    let state: ReviewState = {
      ...base,
      revision_status: "in_review",
      reviews: [review],
      check_blockers: ["1 checklist item(s) are NOT CHECKED."],
    };
    const calls = mockApi({
      ...routes(() => state, {
        [`POST ${proj}/files`]: () => json({ id: "f-ev" }, 201),
        [`PUT ${revs}/r-0/review/rv-1/items/i-1`]: () => {
          const first = review.items[0];
          if (!first) throw new Error("no item");
          const item = { ...first, result: "PASS" as const, checked_by: me.user };
          state = { ...state, reviews: [{ ...review, items: [item] }], check_blockers: [] };
          return json(state);
        },
        [`POST ${revs}/r-0/review/rv-1/signoffs`]: () => {
          state = {
            ...state,
            reviews: [
              {
                ...review,
                status: "checked",
                signoffs: [
                  {
                    id: "so-1",
                    review_type: "check",
                    reviewer: { id: "u-1", full_name: "Asha Rao" },
                    reviewer_role: "QA / Checker Engineer",
                    decision: "approved",
                    comments: "",
                    statement,
                    revision_code: "R0",
                    document_package_id: "pkg-1",
                    content_sha256: "a".repeat(64),
                    signed_at: "2026-12-05T01:00:00Z",
                  },
                ],
              },
            ],
          };
          return json(state, 201);
        },
      }),
      "GET /api/v1/auth/me": () => json(me),
    });
    renderApp(`/projects/${PID}/design`);
    expect(
      await screen.findByText(/Approval is not possible yet: 1 checklist item/),
    ).toBeInTheDocument();
    await userEvent.selectOptions(card().getByLabelText("Result"), "PASS");
    const evidence = new File(["%PDF-1.7 synthetic"], "markup.pdf", { type: "application/pdf" });
    await userEvent.upload(card().getByLabelText("Evidence file (optional)"), evidence);
    await userEvent.click(card().getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(card().queryByText(/Approval is not possible yet/)).not.toBeInTheDocument();
    });
    const signBtn = card().getByRole("button", { name: "Sign check" });
    expect(signBtn).toBeDisabled();
    await userEvent.click(card().getByLabelText(statement));
    await userEvent.click(signBtn);
    expect(await screen.findByText("Checked, waiting for approval")).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/items/i-1"))?.body).toEqual({
      result: "PASS",
      note: "",
      evidence_file_id: "f-ev",
    });
    const signed = calls.find((c) => c.url.endsWith("/signoffs"));
    expect(signed?.body).toEqual({
      review_type: "check",
      decision: "approved",
      comments: "",
      confirm: true,
    });
    expect(card().getByText(/check/, { selector: "li" })).toHaveTextContent("Asha Rao");
  });
});

describe("Issue an approved revision", () => {
  // SYNTHETIC TEST FIXTURE — not design data. Names are synthetic test users.
  const statements = {
    A: "I issue revision R0 for the purpose A - Issued for information. Not a permit.",
    B: "I issue revision R0 for the purpose B - Issued for approval. Not a permit.",
    C: "I issue revision R0 for the purpose C - Issued for construction. Not a permit.",
    D: "I issue revision R0 for the purpose D - As built. Not a permit.",
  };
  const approvedState: IssueState = {
    revision_id: "r-0",
    revision_code: "R0",
    revision_status: "approved",
    issued_at: null,
    purposes: {
      A: "Issued for information",
      B: "Issued for approval",
      C: "Issued for construction",
      D: "As built",
    },
    approved_package_number: 1,
    approved_by: "Ravi Approver",
    checked_by: "Chitra Checker",
    statements,
    blockers: [],
    warnings: [UNVERIFIED],
    issue_packages: [],
    can_retry: false,
  };
  const issuedPackage: PackageSummary = {
    id: "pkg-2",
    package_number: 2,
    design_revision_id: "r-0",
    revision_code: "R0",
    status: "ready",
    package_kind: "issue",
    issue_purpose: "B",
    issue_purpose_label: "Issued for approval",
    issued_by: { id: "u-5", full_name: "Ravi Approver" },
    source_package_number: 1,
    document_count: 7,
    notices: [UNVERIFIED],
    generated_by: { id: "u-5", full_name: "Ravi Approver" },
    created_at: "2026-12-05T00:00:00Z",
    generated_at: "2026-12-05T00:00:05Z",
    failure_message: null,
    job: null,
  };

  function routes(role: "approving_engineer" | "org_owner", extra = {}) {
    const r0 = makeRevision({ status: "approved", editable: false });
    const me =
      role === "approving_engineer" ? makeMe(role, "Approving Engineer") : makeMe(role, "Owner");
    return {
      "GET /api/v1/auth/me": () => json(me),
      [`GET ${proj}`]: () => json(makeProject()),
      [`GET ${revs}`]: () => json([summaryOf(r0)]),
      [`GET ${revs}/r-0`]: () => json(r0),
      [`GET ${revs}/r-0/calculations`]: () => json([]),
      [`GET ${revs}/r-0/document-packages`]: () => json([]),
      [`GET ${revs}/r-0/review`]: () =>
        json({
          revision_id: "r-0",
          revision_code: "R0",
          revision_status: "approved",
          approved_by: null,
          approved_at: null,
          reviews: [],
          findings: [],
          open_findings: 0,
          submit_blockers: ["Revision R0 is approved."],
          check_blockers: [],
          approval_blockers: [],
          check_statement: "",
          approval_statement: "",
        }),
      [`GET ${revs}/r-0/issue`]: () => json(approvedState),
      [`GET /api/v1/organizations/${ORG_ID}/equipment/models`]: () => json([]),
      [`GET /api/v1/organizations/${ORG_ID}/members`]: () => json([]),
      ...extra,
    };
  }

  function card() {
    const c = screen.getByRole("heading", { name: "Issue" }).closest("section");
    if (!c) throw new Error("no card");
    return within(c);
  }

  it("lets the approving engineer choose a purpose, confirm and issue", async () => {
    const calls = mockApi(
      routes("approving_engineer", {
        [`POST ${revs}/r-0/issue`]: () =>
          json(
            {
              ...approvedState,
              revision_status: "issued",
              issued_at: "2026-12-05T00:00:00Z",
              blockers: ["Revision R0 is already issued."],
              issue_packages: [issuedPackage],
            },
            202,
          ),
      }),
    );
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/checked by Chitra Checker/)).toBeInTheDocument();
    expect(card().getByText(UNVERIFIED)).toBeInTheDocument();
    const button = card().getByRole("button", { name: "Issue revision R0" });
    expect(button).toBeDisabled();
    await userEvent.click(card().getByRole("radio", { name: "B - Issued for approval" }));
    expect(button).toBeDisabled(); // the statement is not confirmed yet
    await userEvent.click(card().getByRole("checkbox", { name: statements.B }));
    await userEvent.click(button);
    expect(await card().findByText("Issued package 2 (Issued for approval)")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/issue"));
    expect(post?.body).toEqual({ purpose: "B", note: "", confirm: true });
    expect(card().queryByRole("button", { name: /Issue revision/ })).not.toBeInTheDocument();
  });

  it("shows blockers and keeps the form from other roles", async () => {
    mockApi(
      routes("org_owner", {
        [`GET ${revs}/r-0/issue`]: () =>
          json({
            ...approvedState,
            blockers: ["The client is still reviewing this revision. Wait for their decision."],
          }),
      }),
    );
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText(/client is still reviewing/)).toBeInTheDocument();
    expect(card().queryByRole("button", { name: /Issue revision/ })).not.toBeInTheDocument();
  });

  it("tells other roles only an approving engineer can issue", async () => {
    mockApi(routes("org_owner"));
    renderApp(`/projects/${PID}/design`);
    expect(await screen.findByText("Only an approving engineer can issue.")).toBeInTheDocument();
    expect(card().queryByRole("radio")).not.toBeInTheDocument();
  });
});
