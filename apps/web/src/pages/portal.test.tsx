import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { ClientReview, PortalProject, ProjectClientReviews } from "../api/portal";
import { makeProject } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not design data or real customer data.
const base = `/api/v1/organizations/${ORG_ID}`;
const PID = "p-1";
const NOTICE =
  "Shared for client review. These documents are not issued for construction or submission.";

const review = (over: Partial<ClientReview> = {}): ClientReview => ({
  id: "cr-1",
  review_number: 1,
  design_revision_id: "r-1",
  revision_code: "R0",
  revision_status: "approved",
  package_id: "pkg-1",
  package_number: 1,
  message: "Please review.",
  status: "open",
  shared_by: { id: "u-1", full_name: "Asha Rao" },
  shared_at: "2026-12-05T00:00:00Z",
  decided_by_name: null,
  decided_at: null,
  decision_comment: null,
  decision_statement: null,
  withdrawn_by: null,
  withdrawn_at: null,
  withdraw_reason: null,
  documents: [
    {
      id: "d-1",
      document_type: "single_line_diagram",
      title: "Single-line diagram",
      document_number: "PRJ-0001-SLD",
      revision_code: "R0",
      file_id: "f-1",
      csv_file_id: null,
      dxf_file_id: "f-2",
      svg_file_id: null,
      sha256: "0".repeat(64),
    },
  ],
  comments: [],
  open_comment_count: 0,
  ...over,
});

const portalProject = (over: Partial<PortalProject> = {}): PortalProject => ({
  id: PID,
  project_number: "PRJ-0001",
  name: "Synthetic rooftop",
  country_code: "IN",
  location: "Pune, Maharashtra",
  status: "client_review",
  awaiting_decision: true,
  latest_shared_at: "2026-12-05T00:00:00Z",
  client: { id: "c-1", company_name: "Synthetic Client A" },
  reviews: [review()],
  issued_packages: [],
  decision_statements: {
    accepted: "I accept these documents. It is not a permit or authority approval.",
    changes_requested: "I request a revision of these documents.",
  },
  notice: NOTICE,
  ...over,
});

beforeEach(() => {
  localStorage.clear();
});

describe("Client portal", () => {
  it("sends client users to their projects and records a revision request", async () => {
    const decided = portalProject({
      awaiting_decision: false,
      reviews: [
        review({
          status: "changes_requested",
          decided_by_name: "Asha Rao",
          decided_at: "2026-12-05T01:00:00Z",
          decision_comment: "Move the inverter.",
        }),
      ],
    });
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_admin", "Client Admin")),
      [`GET ${base}/portal/quotes`]: () => json([]),
      [`GET ${base}/portal/projects`]: () => json([portalProject()]),
      [`GET ${base}/portal/projects/${PID}`]: () => json(portalProject()),
      [`POST ${base}/portal/projects/${PID}/reviews/cr-1/decision`]: () => json(decided),
    });
    renderApp("/");

    const link = await screen.findByRole("link", { name: "Synthetic rooftop" });
    expect(screen.getByText("Waiting for your decision")).toBeInTheDocument();
    // Client users don't see the internal navigation.
    expect(screen.queryByRole("link", { name: "Projects" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Standards/ })).toBeNull();

    await userEvent.click(link);
    expect(await screen.findByText(NOTICE)).toBeInTheDocument();
    expect(screen.getByText("PDF").closest("a")).toHaveAttribute(
      "href",
      expect.stringContaining(`/portal/projects/${PID}/files/f-1/download`),
    );
    expect(screen.getByText("DXF files are DXF, not DWG.")).toBeInTheDocument();

    const record = screen.getByRole("button", { name: "Record decision" });
    expect(record).toBeDisabled();
    await userEvent.click(screen.getByLabelText("Request a revision"));
    await userEvent.click(screen.getByLabelText("I request a revision of these documents."));
    expect(record).toBeDisabled(); // the change needs a description
    await userEvent.type(screen.getByLabelText("Changes needed"), "Move the inverter.");
    await userEvent.click(record);

    expect(await screen.findByText("Client requested changes")).toBeInTheDocument();
    expect(calls.find((c) => c.url.endsWith("/decision"))?.body).toEqual({
      decision: "changes_requested",
      comment: "Move the inverter.",
      confirm_statement: true,
    });
    expect(screen.queryByRole("button", { name: "Record decision" })).toBeNull();
  });

  it("lets a client viewer read and download but not comment or decide", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_viewer", "Client Viewer")),
      [`GET ${base}/portal/projects/${PID}`]: () => json(portalProject()),
    });
    renderApp(`/portal/projects/${PID}`);

    expect(await screen.findByText("Single-line diagram")).toBeInTheDocument();
    expect(screen.getByText(/Your client admin records the decision/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Post comment" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Record decision" })).toBeNull();
  });

  it("shows the issued documents of a reviewed revision", async () => {
    const issued = portalProject({
      awaiting_decision: false,
      reviews: [review({ status: "accepted" })],
      issued_packages: [
        {
          id: "pkg-2",
          package_number: 2,
          revision_code: "R0",
          purpose: "Issued for construction",
          issued_at: "2026-12-05T02:00:00Z",
          documents: [
            {
              id: "d-9",
              document_type: "package_index",
              title: "Document package index",
              document_number: "PRJ-0001-IDX",
              revision_code: "R0",
              file_id: "f-9",
              csv_file_id: null,
              dxf_file_id: null,
              svg_file_id: null,
              sha256: "9".repeat(64),
            },
          ],
        },
      ],
    });
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_viewer", "Client Viewer")),
      [`GET ${base}/portal/projects/${PID}`]: () => json(issued),
    });
    renderApp(`/portal/projects/${PID}`);
    const section = await screen.findByRole("region", { name: "Issued package 2" });
    expect(section).toHaveTextContent("Issued documents · Rev R0 · Issued for construction");
    expect(section).toHaveTextContent(/not a permit, interconnection/);
    const link = Array.from(section.querySelectorAll("a")).find((a) =>
      a.getAttribute("href")?.includes("/files/f-9/download"),
    );
    expect(link).toBeTruthy();
  });

  it("shows an empty state before anything is shared", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("client_viewer", "Client Viewer")),
      [`GET ${base}/portal/quotes`]: () => json([]),
      [`GET ${base}/portal/projects`]: () => json([]),
    });
    renderApp("/portal");
    expect(await screen.findByText(/No documents have been shared with you yet/)).toBeVisible();
  });
});

describe("Client review on the project page", () => {
  const blocked: ProjectClientReviews = {
    client: { id: "c-1", company_name: "Synthetic Client A" },
    client_user_count: 1,
    share_blockers: [],
    shareable_revisions: [{ id: "r-1", revision_code: "R0" }],
    reviews: [],
    notice: NOTICE,
  };

  it("shares an approved revision and shows client and internal comments", async () => {
    const shared: ProjectClientReviews = {
      ...blocked,
      share_blockers: ["A package is already waiting for the client's decision."],
      reviews: [
        review({
          open_comment_count: 2,
          comments: [
            {
              id: "cm-1",
              client_review_id: "cr-1",
              document_id: "d-1",
              reply_to_id: null,
              author: { id: "u-9", full_name: "Client Person" },
              author_side: "client",
              text: "Check the inverter tag.",
              location: "Sheet 2",
              visibility: "client",
              status: "open",
              resolved_by: null,
              resolved_at: null,
              created_at: "2026-12-05T00:00:00Z",
            },
            {
              id: "cm-2",
              client_review_id: "cr-1",
              document_id: null,
              reply_to_id: "cm-1",
              author: { id: "u-1", full_name: "Asha Rao" },
              author_side: "internal",
              text: "Confirm with the site team.",
              location: "",
              visibility: "internal",
              status: "open",
              resolved_by: null,
              resolved_at: null,
              created_at: "2026-12-05T00:01:00Z",
            },
          ],
        }),
      ],
    };
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/projects/${PID}`]: () => json(makeProject({ id: PID })),
      "GET /api/v1/rules/packs": () => json([]),
      [`GET ${base}/projects/${PID}/activity`]: () => json([]),
      [`GET ${base}/projects/${PID}/files`]: () => json([]),
      [`GET ${base}/projects/${PID}/document-packages`]: () => json([]),
      [`GET ${base}/projects/${PID}/quotes`]: () =>
        json({
          quotes: [],
          tax_rates: [],
          credit_balance: 0,
          credits_per_project: null,
          send_blockers: [],
        }),
      [`GET ${base}/projects/${PID}/client-reviews`]: () => json(blocked),
      [`POST ${base}/projects/${PID}/client-reviews`]: () => json(shared, 201),
    });
    renderApp(`/projects/${PID}`);

    await userEvent.type(
      await screen.findByLabelText("Message to the client (optional)"),
      "Please review.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Share with Synthetic Client A" }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === "POST")?.body).toEqual({
        design_revision_id: "r-1",
        message: "Please review.",
      });
    });
    expect(await screen.findByText("Check the inverter tag.")).toBeInTheDocument();
    expect(screen.getByText("Internal only")).toBeInTheDocument();
    expect(screen.getByText("Comments (2 open of 2)")).toBeInTheDocument();
    expect(screen.getByText("Single-line diagram · Sheet 2")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Mark resolved" })).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Withdraw from client" })).toBeDisabled();
  });
});
