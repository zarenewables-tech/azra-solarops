import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const base = `/api/v1/organizations/${ORG_ID}`;
// SYNTHETIC TEST FIXTURE
const members = [
  {
    membership_id: "m-1",
    user_id: "u-1",
    email: "asha@example.com",
    full_name: "Asha Rao",
    role: "org_owner",
    role_label: "Organisation Owner",
    status: "active",
    joined_at: null,
  },
  {
    membership_id: "m-2",
    user_id: "u-2",
    email: "ravi@example.com",
    full_name: "Ravi K",
    role: "design_engineer",
    role_label: "Design Engineer",
    status: "active",
    joined_at: null,
  },
];
const roles = [
  { role: "org_owner", label: "Organisation Owner", permissions: [] },
  { role: "org_admin", label: "Organisation Admin", permissions: [] },
  { role: "design_engineer", label: "Design Engineer", permissions: [] },
  { role: "qa_checker", label: "QA / Checker Engineer", permissions: [] },
  { role: "client_admin", label: "Client Admin", permissions: [] },
];

beforeEach(() => {
  localStorage.clear();
});

describe("Team page", () => {
  it("lets an owner invite and change roles", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/members`]: () => json(members),
      [`GET ${base}/roles`]: () => json(roles),
      [`GET ${base}/invitations`]: () => json([]),
      [`POST ${base}/invitations`]: () =>
        json(
          {
            id: "i-1",
            email: "new@example.com",
            role: "qa_checker",
            role_label: "QA / Checker Engineer",
            expires_at: "2026-12-11T00:00:00Z",
            created_at: "2026-12-04T00:00:00Z",
            email_sent: true,
          },
          201,
        ),
      [`PATCH ${base}/members/m-2`]: () =>
        json({ ...members[1], role: "qa_checker", role_label: "QA / Checker Engineer" }),
    });
    renderApp("/team");

    const row = (await screen.findByText("Ravi K")).closest("tr");
    if (!row) throw new Error("row not found");
    await userEvent.selectOptions(within(row).getByLabelText("Role for Ravi K"), "qa_checker");
    await waitFor(() => {
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ role: "qa_checker" });
    });
    // The owner's own row has no controls: nobody changes their own role.
    const ownRow = screen.getByText("Asha Rao (you)").closest("tr");
    expect(ownRow && within(ownRow).queryByRole("button")).toBeNull();

    await userEvent.type(screen.getByLabelText("Email address"), "new@example.com");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "qa_checker");
    await userEvent.click(screen.getByRole("button", { name: "Send invitation" }));
    expect(await screen.findByText("Invitation sent to new@example.com.")).toBeInTheDocument();
  });

  it("shows engineers a read-only list and hides admin navigation", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("design_engineer", "Design Engineer")),
      [`GET ${base}/members`]: () => json(members),
      [`GET ${base}/roles`]: () => json(roles),
    });
    renderApp("/team");

    expect(await screen.findByText("Ravi K")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
    expect(screen.queryByText("Invite someone")).toBeNull();
    expect(screen.queryByRole("link", { name: "Audit log" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Organisation settings" })).toBeNull();
  });

  it("shows an error when members cannot be loaded", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/members`]: () => json({ detail: "Your role does not allow this action." }, 403),
      [`GET ${base}/roles`]: () => json(roles),
      [`GET ${base}/invitations`]: () => json([]),
    });
    renderApp("/team");

    expect(await screen.findByText("Your role does not allow this action.")).toBeInTheDocument();
  });

  it("links a client user invitation to a client company", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/members`]: () => json(members),
      [`GET ${base}/roles`]: () => json(roles),
      [`GET ${base}/invitations`]: () => json([]),
      // SYNTHETIC TEST FIXTURE
      [`GET ${base}/clients`]: () =>
        json([
          {
            id: "c-1",
            company_name: "Synthetic Client A",
            country: "IN",
            status: "active",
            primary_contact: null,
            project_count: 1,
            created_at: "2026-12-04T00:00:00Z",
          },
        ]),
      [`POST ${base}/invitations`]: () =>
        json(
          {
            id: "i-2",
            email: "client@example.com",
            role: "client_admin",
            role_label: "Client Admin",
            client_id: "c-1",
            expires_at: "2026-12-11T00:00:00Z",
            created_at: "2026-12-04T00:00:00Z",
            email_sent: true,
          },
          201,
        ),
    });
    renderApp("/team");

    // An internal member can only be given internal roles.
    const row = (await screen.findByText("Ravi K")).closest("tr");
    if (!row) throw new Error("row not found");
    const options = within(within(row).getByLabelText("Role for Ravi K"))
      .getAllByRole("option")
      .map((o) => (o as HTMLOptionElement).value);
    expect(options).not.toContain("client_admin");

    await userEvent.type(screen.getByLabelText("Email address"), "client@example.com");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "client_admin");
    const send = screen.getByRole("button", { name: "Send invitation" });
    expect(send).toBeDisabled();
    await userEvent.selectOptions(await screen.findByLabelText("Client company"), "c-1");
    await userEvent.click(send);
    expect(await screen.findByText("Invitation sent to client@example.com.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      email: "client@example.com",
      role: "client_admin",
      client_id: "c-1",
    });
  });
});
