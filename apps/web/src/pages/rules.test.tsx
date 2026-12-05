import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Pack, PackSummary, Profile, ProfileSummary, StandardsSource } from "../api/rules";
import { makeProject, PID } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not design data. Sources, factors and clause numbers are invented
// placeholders and are not engineering guidance.
const SOURCE: StandardsSource = {
  id: "s-1",
  region: "IN",
  publisher: "SYNTHETIC publisher",
  document_title: "SYNTHETIC document",
  document_id: "SYN-1",
  edition: "2000",
  amendment: "",
  source_url: "https://example.com/synthetic",
  access_date: null,
  copyright_access_notes: "",
  notes: "",
  status: "verified",
  verified_by: { id: "u-9", full_name: "Ravi Iyer" },
  verified_at: "2026-12-05T00:00:00Z",
  verification_note: "SYNTHETIC",
  label: "SYNTHETIC publisher — SYN-1, 2000",
};

const SUMMARY: PackSummary = {
  id: "p-1",
  pack_key: "syn-in",
  name: "SYNTHETIC IN pack",
  version: "1",
  country_code: "IN",
  scope: "",
  jurisdiction_level: "national",
  jurisdiction_key: "",
  effective_from: "2026-01-01",
  effective_to: null,
  status: "published",
  rule_count: 1,
  approved_at: "2026-12-05T00:00:00Z",
  content_sha256: "a".repeat(64),
  label: "SYNTHETIC IN pack v1",
};

function makePack(overrides: Partial<Pack> = {}): Pack {
  return {
    ...SUMMARY,
    change_summary: "",
    previous_version_id: null,
    created_by: { id: "u-1", full_name: "Asha Rao" },
    submitted_by: null,
    submitted_at: null,
    approved_by: null,
    review_note: "",
    retired_by: null,
    retired_at: null,
    rules: [],
    publish_problems: [],
    ...overrides,
  };
}

const PROFILE_SUMMARY: ProfileSummary = {
  id: "j-1",
  profile_key: "syn-in-dl",
  profile_version: "1",
  name: "SYNTHETIC Delhi DISCOM profile",
  label: "SYNTHETIC Delhi DISCOM profile v1",
  country_code: "IN",
  jurisdiction_level: "utility",
  state_region: "SYNTHETIC state",
  county_city: "",
  authority_name: "",
  utility_name: "SYNTHETIC DISCOM",
  status: "verified",
  current: true,
  review_due_at: "2027-06-01",
  verified_at: "2026-12-05T00:00:00Z",
};

function makeProfile(overrides: Partial<Profile> = {}): Profile {
  return {
    ...PROFILE_SUMMARY,
    regulator_name: "",
    code_editions: [],
    checklist_items: [{ item: "SYNTHETIC checklist item", evidence: "SYNTHETIC web page" }],
    evidence: [{ label: "SYNTHETIC web page", url: "https://example.com/syn", accessed: null }],
    notes: "",
    recommended_rule_pack: null,
    change_summary: "",
    previous_version_id: null,
    created_by: { id: "u-1", full_name: "Asha Rao" },
    submitted_by: { id: "u-9", full_name: "Ravi Iyer" },
    submitted_at: "2026-12-05T00:00:00Z",
    verified_by: null,
    review_note: "",
    withdrawn_by: null,
    withdrawn_at: null,
    review_problems: [],
    created_at: "2026-12-05T00:00:00Z",
    updated_at: "2026-12-05T00:00:00Z",
    ...overrides,
  };
}

function admin() {
  const me = makeMe();
  return { ...me, user: { ...me.user, is_platform_admin: true } };
}

describe("Standards & rules page", () => {
  it("shows published packs and sources read-only to organisation users", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/rules/packs": () => json([SUMMARY]),
      "GET /api/v1/rules/sources": () => json([{ ...SOURCE, status: "registered" }]),
      "GET /api/v1/rules/jurisdictions": () => json([PROFILE_SUMMARY]),
    });
    renderApp("/rules");
    expect(await screen.findByRole("link", { name: "SYNTHETIC IN pack v1" })).toBeInTheDocument();
    expect(screen.getByText("Published")).toBeInTheDocument();
    expect(screen.getByText("Not yet checked")).toBeInTheDocument();
    expect(screen.getByText(/Only Azra platform administrators/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New rule pack" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark verified" })).not.toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "SYNTHETIC Delhi DISCOM profile v1" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New profile" })).not.toBeInTheDocument();
  });

  it("lets an administrator verify a source with a note", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/packs": () => json([]),
      "GET /api/v1/rules/sources": () => json([{ ...SOURCE, status: "registered" }]),
      "POST /api/v1/admin/standards-sources/s-1/status": () => json(SOURCE),
      "GET /api/v1/rules/jurisdictions": () => json([]),
    });
    renderApp("/rules");
    expect(await screen.findByText(/No rule packs yet/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Mark verified" }));
    const confirm = screen.getByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/What you checked/), "Edition 2000 held");
    await userEvent.click(confirm);
    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({
        status: "verified",
        note: "Edition 2000 held",
      });
    });
  });
});

describe("Rule pack page", () => {
  it("lists what blocks publishing and adds a rule with a hand-worked test case", async () => {
    const draft = makePack({
      status: "draft",
      effective_from: null,
      content_sha256: null,
      approved_at: null,
      publish_problems: ["The effective-from date is missing.", "The pack has no rules."],
    });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/packs/p-1": () => json(draft),
      "GET /api/v1/rules/catalogue": () =>
        json([
          {
            key: "pv.mppt_operating_current_factor",
            title: "MPPT operating-current design factor",
            module_key: "pv_strings",
            description: "Multiplies the sum of string Imp.",
            test_output_keys: ["design_current_a"],
          },
        ]),
      "GET /api/v1/rules/sources": () => json([SOURCE]),
      "POST /api/v1/admin/rule-packs/p-1/rules": () => json(draft),
    });
    renderApp("/rules/packs/p-1");
    expect(await screen.findByText("Not ready to publish:")).toBeInTheDocument();
    expect(screen.getByText("The pack has no rules.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit for review" })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    await userEvent.type(screen.getByLabelText("Factor (dimensionless)"), "1.25");
    await userEvent.selectOptions(
      screen.getByLabelText("Source"),
      await screen.findByRole("option", { name: SOURCE.label }),
    );
    await userEvent.type(screen.getByLabelText(/Clause or table/), "SYN clause 0");
    await userEvent.type(screen.getByLabelText("Test current (A)"), "8");
    await userEvent.type(screen.getByLabelText("Expected design current (A)"), "10");
    const form = screen.getByLabelText("Factor (dimensionless)").closest("form");
    const submit = form?.querySelector("button[type=submit]");
    if (!submit) throw new Error("no submit button");
    await userEvent.click(submit);
    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({
        rule_key: "pv.mppt_operating_current_factor",
        parameters: { factor: "1.25" },
        source_id: "s-1",
        source_clause_reference: "SYN clause 0",
        test_cases: [
          { name: "8 A", input: { current_a: "8" }, expected: { design_current_a: "10" } },
        ],
      });
    });
  });

  it("does not let the submitter approve their own pack", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/packs/p-1": () =>
        json(makePack({ status: "in_review", submitted_by: { id: "u-1", full_name: "Asha" } })),
    });
    renderApp("/rules/packs/p-1");
    expect(await screen.findByText(/a different platform administrator/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve and publish" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Return to draft" })).toBeInTheDocument();
  });

  it("shows a published pack read-only to organisation users", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/rules/packs/p-1": () =>
        json(makePack({ approved_by: { id: "u-9", full_name: "Ravi Iyer" } })),
    });
    renderApp("/rules/packs/p-1");
    expect(await screen.findByText(/after review by Ravi Iyer/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Review and release" })).not.toBeInTheDocument();
  });
});

describe("Project rule pack", () => {
  const base = `/api/v1/organizations/${ORG_ID}/projects/${PID}`;

  it("needs the reviewer's confirmation before selecting a pack", async () => {
    const selected = makeProject({
      rule_pack: {
        id: "p-1",
        pack_key: "syn-in",
        name: "SYNTHETIC IN pack",
        version: "1",
        label: "SYNTHETIC IN pack v1",
        country_code: "IN",
        jurisdiction_level: "national",
        jurisdiction_key: "",
        effective_from: "2026-01-01",
        effective_to: null,
        status: "published",
        content_sha256: "a".repeat(64),
        selected_by: { id: "u-1", full_name: "Asha Rao" },
        selected_at: "2026-12-05T00:00:00Z",
        reference_date: "2026-12-05",
        usable: true,
        problem: null,
      },
    });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}`]: () => json(makeProject()),
      [`GET ${base}/activity`]: () => json([]),
      "GET /api/v1/rules/packs": () => json([SUMMARY]),
      [`PUT ${base}/rule-pack`]: () => json(selected),
    });
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText(/No rule pack selected/)).toBeInTheDocument();
    await userEvent.selectOptions(await screen.findByLabelText("Choose a published pack"), "p-1");
    const use = screen.getByRole("button", { name: "Use this rule pack" });
    expect(use).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/I confirm that this rule pack applies/));
    await userEvent.click(use);
    expect(await screen.findByText("In use")).toBeInTheDocument();
    expect(screen.getByText(/Confirmed applicable by Asha Rao/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      rule_pack_id: "p-1",
      confirm: true,
    });
  });

  it("shows why a selected pack cannot be used", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${base}`]: () =>
        json(
          makeProject({
            rule_pack: {
              id: "p-1",
              pack_key: "syn-in",
              name: "SYNTHETIC IN pack",
              version: "1",
              label: "SYNTHETIC IN pack v1",
              country_code: "IN",
              jurisdiction_level: "national",
              jurisdiction_key: "",
              effective_from: "2026-01-01",
              effective_to: null,
              status: "retired",
              content_sha256: null,
              selected_by: null,
              selected_at: null,
              reference_date: "2026-12-05",
              usable: false,
              problem: "Rule pack SYNTHETIC IN pack v1 is retired; select another.",
            },
          }),
        ),
      [`GET ${base}/activity`]: () => json([]),
    });
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText("Cannot be used")).toBeInTheDocument();
    expect(screen.getByText(/is retired; select another/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use this rule pack" })).not.toBeInTheDocument();
  });
});

describe("Jurisdiction profile page", () => {
  it("blocks review until the draft is complete and shows why", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/jurisdictions/j-1": () =>
        json(
          makeProfile({
            status: "draft",
            submitted_by: null,
            review_problems: ["An India profile needs the DISCOM."],
          }),
        ),
    });
    renderApp("/rules/jurisdictions/j-1");
    expect(await screen.findByText("Not ready for review:")).toBeInTheDocument();
    expect(screen.getByText("An India profile needs the DISCOM.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit for review" })).toBeDisabled();
  });

  it("lets a second administrator verify with a note", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/jurisdictions/j-1": () => json(makeProfile({ status: "in_review" })),
      "POST /api/v1/admin/jurisdiction-profiles/j-1/verify": () => json(makeProfile()),
    });
    renderApp("/rules/jurisdictions/j-1");
    await userEvent.click(await screen.findByRole("button", { name: "Verify profile" }));
    await userEvent.type(
      screen.getByLabelText("What you checked against the evidence"),
      "SYNTHETIC check",
    );
    await userEvent.click(screen.getByRole("button", { name: "Verify profile" }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({ note: "SYNTHETIC check" });
    });
  });

  it("does not let the submitter verify their own profile", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/rules/jurisdictions/j-1": () =>
        json(makeProfile({ status: "in_review", submitted_by: { id: "u-1", full_name: "Asha" } })),
    });
    renderApp("/rules/jurisdictions/j-1");
    expect(await screen.findByText(/a different platform administrator/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Verify profile" })).not.toBeInTheDocument();
  });
});

describe("Project jurisdiction profile", () => {
  const base = `/api/v1/organizations/${ORG_ID}/projects/${PID}`;

  it("links only a verified, in-date profile after confirmation", async () => {
    const linked = makeProject();
    linked.jurisdiction = {
      ...linked.jurisdiction,
      verified_status: "verified",
      label: "Jurisdiction profile verified",
      profile: {
        id: "j-1",
        label: PROFILE_SUMMARY.label,
        status: "verified",
        review_due_at: "2027-06-01",
        linked_by: { id: "u-1", full_name: "Asha Rao" },
        linked_at: "2026-12-05T00:00:00Z",
        problem: null,
      },
    };
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}`]: () => json(makeProject()),
      [`GET ${base}/activity`]: () => json([]),
      "GET /api/v1/rules/packs": () => json([]),
      "GET /api/v1/rules/jurisdictions": () =>
        json([
          PROFILE_SUMMARY,
          { ...PROFILE_SUMMARY, id: "j-2", label: "SYNTHETIC overdue v1", current: false },
          { ...PROFILE_SUMMARY, id: "j-3", label: "SYNTHETIC draft v1", status: "draft" },
        ]),
      [`PUT ${base}/jurisdiction-profile`]: () => json(linked),
    });
    renderApp(`/projects/${PID}`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Link a verified jurisdiction profile" }),
    );
    const select = await screen.findByLabelText("Verified jurisdiction profile");
    expect(screen.queryByRole("option", { name: "SYNTHETIC overdue v1" })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "SYNTHETIC draft v1" })).not.toBeInTheDocument();
    await userEvent.selectOptions(select, "j-1");
    const link = screen.getByRole("button", { name: "Link profile" });
    expect(link).toBeDisabled();
    await userEvent.click(
      screen.getByRole("checkbox", { name: linked.jurisdiction.link_statement }),
    );
    await userEvent.click(link);
    expect(await screen.findByText(/linked by Asha Rao/)).toBeInTheDocument();
    expect(screen.getByText(/does not make the project compliant/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      profile_id: "j-1",
      confirm: true,
    });
  });

  it("shows why a linked profile no longer counts", async () => {
    const project = makeProject();
    project.jurisdiction = {
      ...project.jurisdiction,
      verified_status: "expired",
      profile: {
        id: "j-1",
        label: PROFILE_SUMMARY.label,
        status: "withdrawn",
        review_due_at: "2027-06-01",
        linked_by: null,
        linked_at: null,
        problem: "The linked profile was withdrawn; link a current one.",
      },
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${base}`]: () => json(project),
      [`GET ${base}/activity`]: () => json([]),
    });
    renderApp(`/projects/${PID}`);
    expect(await screen.findByText(/was withdrawn; link a current one/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Link a verified jurisdiction profile" }),
    ).not.toBeInTheDocument();
  });
});
