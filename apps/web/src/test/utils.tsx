import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { App } from "../App";
import type { Me, MembershipSummary, Permission, Role } from "../api/identity";
import { AuthProvider } from "../auth/AuthContext";

export function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export interface Call {
  method: string;
  url: string;
  body: unknown;
  headers: Record<string, string>;
}

type Handler = (call: Call) => Response;

/** Route fetch calls by "METHOD /path" (query string ignored). Unknown routes fail the test. */
export function mockApi(routes: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const body: unknown = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const call = { method, url, body, headers };
    calls.push(call);
    const handler = routes[`${method} ${url.split("?")[0] ?? url}`];
    if (!handler) return Promise.reject(new Error(`Unexpected fetch: ${method} ${url}`));
    return Promise.resolve(handler(call));
  });
  return calls;
}

const PROJECT_ADMIN: Permission[] = [
  "clients.manage",
  "clients.read",
  "files.read",
  "files.upload",
  "jurisdiction.acknowledge",
  "rule_pack.select",
  "projects.create",
  "projects.read",
  "projects.status",
  "projects.update",
  "equipment.read",
  "equipment.manage",
  "equipment.verify",
  "design.read",
  "design.edit",
  "calculations.read",
  "calculations.run",
  "documents.read",
  "documents.generate",
  "qa.read",
  "qa.templates_manage",
  "review.submit",
  "findings.resolve",
  "client_review.share",
  "client_review.respond",
];

const PERMS: Record<string, Permission[]> = {
  org_owner: [
    "audit.read",
    "billing.manage",
    "billing.read",
    "quotes.manage",
    "quotes.read",
    "tax_rates.manage",
    "analytics.read",
    "workload.manage",
    "members.manage",
    "members.read",
    "org.read",
    "org.update",
    ...PROJECT_ADMIN,
  ],
  org_admin: [
    "audit.read",
    "billing.read",
    "quotes.manage",
    "quotes.read",
    "tax_rates.manage",
    "analytics.read",
    "workload.manage",
    "members.manage",
    "members.read",
    "org.read",
    "org.update",
    ...PROJECT_ADMIN,
  ],
  design_engineer: [
    "members.read",
    "org.read",
    "clients.read",
    "projects.read",
    "projects.update",
    "files.read",
    "files.upload",
    "jurisdiction.acknowledge",
    "rule_pack.select",
    "equipment.read",
    "equipment.manage",
    "equipment.verify",
    "design.read",
    "design.edit",
    "calculations.read",
    "calculations.run",
    "documents.read",
    "documents.generate",
    "qa.read",
    "review.submit",
    "findings.resolve",
  ],
  cad_designer: [
    "members.read",
    "org.read",
    "clients.read",
    "projects.read",
    "files.read",
    "files.upload",
    "equipment.read",
    "equipment.manage",
    "design.read",
    "calculations.read",
    "documents.read",
    "documents.generate",
    "qa.read",
    "findings.resolve",
  ],
  qa_checker: [
    "members.read",
    "org.read",
    "clients.read",
    "projects.read",
    "files.read",
    "jurisdiction.acknowledge",
    "rule_pack.select",
    "equipment.read",
    "equipment.verify",
    "design.read",
    "calculations.read",
    "calculations.run",
    "documents.read",
    "documents.generate",
    "qa.read",
    "qa.check",
  ],
  approving_engineer: [
    "members.read",
    "org.read",
    "clients.read",
    "projects.read",
    "files.read",
    "jurisdiction.acknowledge",
    "rule_pack.select",
    "equipment.read",
    "equipment.verify",
    "design.read",
    "calculations.read",
    "calculations.run",
    "documents.read",
    "documents.generate",
    "documents.issue",
    "qa.read",
    "qa.check",
    "review.approve",
  ],
  client_viewer: ["org.read", "portal.read"],
  client_admin: ["org.read", "portal.comment", "portal.decide", "portal.read"],
};

export const ORG_ID = "11111111-1111-4111-8111-111111111111";

// SYNTHETIC TEST FIXTURE — not real customer data.
export function makeMe(role: Role = "org_owner", label = "Organisation Owner"): Me {
  const membership: MembershipSummary = {
    membership_id: "m-1",
    organization: {
      id: ORG_ID,
      legal_name: "Sunrise EPC Pvt Ltd",
      display_name: "Sunrise EPC",
      registration_country: "IN",
      default_currency: "INR",
      timezone: "Asia/Kolkata",
      default_unit_system: "metric",
    },
    role,
    role_label: label,
    permissions: PERMS[role] ?? ["org.read"],
  };
  return {
    user: {
      id: "u-1",
      email: "asha@example.com",
      full_name: "Asha Rao",
      mfa_enabled: false,
      is_platform_admin: false,
    },
    memberships: [membership],
  };
}

export function renderApp(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
