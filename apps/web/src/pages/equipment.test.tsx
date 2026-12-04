import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { EquipmentModel, ModelSummary } from "../api/equipment";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const eq = `/api/v1/organizations/${ORG_ID}/equipment`;
const MID = "33333333-3333-4333-8333-333333333333";

// SYNTHETIC TEST FIXTURE — not design data. Names and ratings are invented placeholders.
function makeModel(overrides: Partial<EquipmentModel> = {}): EquipmentModel {
  return {
    id: MID,
    manufacturer: {
      id: "mf-1",
      name: "Synthetic Solar Co",
      website: null,
      country: null,
      status: "active",
    },
    equipment_type: "module",
    model_number: "SYN-100",
    datasheet_revision: "A",
    has_datasheet: false,
    verification_status: "unverified",
    missing_fields: ["max_series_fuse_a"],
    archived: false,
    updated_at: "2026-12-04T00:00:00Z",
    valid_from: null,
    valid_to: null,
    specifications: { pmax_stc_w: "100", voc_v: "20" },
    notes: null,
    datasheet_file_id: null,
    datasheet_filename: null,
    verification_note: null,
    verified_by: null,
    verified_at: null,
    certifications: [],
    created_by: null,
    created_at: "2026-12-04T00:00:00Z",
    ...overrides,
  };
}

function summary(m: EquipmentModel): ModelSummary {
  const {
    id,
    manufacturer,
    equipment_type,
    model_number,
    datasheet_revision,
    has_datasheet,
    verification_status,
    missing_fields,
    archived,
    updated_at,
  } = m;
  return {
    id,
    manufacturer,
    equipment_type,
    model_number,
    datasheet_revision,
    has_datasheet,
    verification_status,
    missing_fields,
    archived,
    updated_at,
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("Equipment library", () => {
  it("lists entries with their review state and filters by type", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${eq}/models`]: () => json([summary(makeModel())]),
    });
    renderApp("/equipment");
    expect(await screen.findByText("Synthetic Solar Co SYN-100")).toBeInTheDocument();
    expect(screen.getByText("Unverified — engineer review required")).toBeInTheDocument();
    expect(screen.getByText("No datasheet")).toBeInTheDocument();
    expect(screen.getByText("1 ratings missing")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Equipment library" })).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Type"), "inverter");
    await waitFor(() => {
      expect(calls.some((c) => c.url.includes("equipment_type=inverter"))).toBe(true);
    });
  });

  it("shows missing ratings and blocks verification until a datasheet exists", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${eq}/models`]: () => json([summary(makeModel())]),
      [`GET ${eq}/models/${MID}`]: () => json(makeModel()),
    });
    renderApp("/equipment");
    await userEvent.click(await screen.findByText("Synthetic Solar Co SYN-100"));
    expect(await screen.findByText(/Engineer review required: these ratings/)).toHaveTextContent(
      "Maximum series fuse rating (A)",
    );
    expect(screen.getByRole("button", { name: "Mark as verified" })).toBeDisabled();
    expect(screen.getByText(/No datasheet uploaded/)).toBeInTheDocument();
  });

  it("creates a manufacturer and model with only the entered ratings", async () => {
    const created = makeModel();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${eq}/models`]: () => json([]),
      [`GET ${eq}/manufacturers`]: () => json([]),
      [`POST ${eq}/manufacturers`]: () => json(created.manufacturer, 201),
      [`POST ${eq}/models`]: () => json(created, 201),
      [`GET ${eq}/models/${MID}`]: () => json(created),
    });
    renderApp("/equipment");
    expect(await screen.findByText(/No equipment yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add equipment" }));
    await userEvent.selectOptions(await screen.findByLabelText("Manufacturer"), "__new__");
    await userEvent.type(screen.getByLabelText("New manufacturer name"), "Synthetic Solar Co");
    await userEvent.type(screen.getByLabelText("Model number"), "SYN-100");
    await userEvent.type(screen.getByLabelText("Maximum power at STC (W)"), "100");
    await userEvent.click(screen.getByRole("button", { name: "Save equipment" }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/models"))).toBe(true);
    });
    const post = calls.find((c) => c.method === "POST" && c.url.endsWith("/models"));
    expect(post?.body).toMatchObject({
      manufacturer_id: "mf-1",
      equipment_type: "module",
      model_number: "SYN-100",
      specifications: { pmax_stc_w: "100" },
    });
  });

  it("hides editing and verification for roles without permission", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("cad_designer", "CAD Designer")),
      [`GET ${eq}/models`]: () => json([summary(makeModel())]),
      [`GET ${eq}/models/${MID}`]: () => json(makeModel()),
    });
    renderApp("/equipment");
    await userEvent.click(await screen.findByText("Synthetic Solar Co SYN-100"));
    expect(await screen.findByRole("button", { name: "Edit ratings" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as verified" })).not.toBeInTheDocument();
  });

  it("shows the error from the server", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${eq}/models`]: () => json({ detail: "Your role does not allow this action." }, 403),
    });
    renderApp("/equipment");
    expect(await screen.findByRole("alert")).toHaveTextContent("does not allow");
  });
});
