import { apiDelete, apiGet, apiPost, apiPut } from "./client";
import type { PersonRef } from "./projects";

/** Mirrors apps/api/azra_api/quotes/schemas.py (ADR 0016). Money is a decimal string. */

export type QuoteStatus = "draft" | "sent" | "approved" | "declined" | "withdrawn" | "superseded";

export interface TaxRateInput {
  code: string;
  name: string;
  country: "IN" | "US";
  rate_percent: string;
  effective_from: string;
  effective_to: string | null;
  source_note: string;
}

export interface TaxRate extends TaxRateInput {
  id: string;
  status: "active" | "retired";
  created_by: PersonRef | null;
  created_at: string;
}

export interface LineInput {
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  tax_rate_id: string | null;
}

export interface Line extends LineInput {
  amount: string;
  tax_code: string | null;
  tax_name: string | null;
  tax_rate_percent: string | null;
  tax_amount: string;
}

export interface QuoteInput {
  title: string;
  scope_summary: string;
  deliverables: string[];
  assumptions: string[];
  exclusions: string[];
  line_items: LineInput[];
  credits_required: number;
  valid_until: string;
}

export interface Quote extends Omit<QuoteInput, "line_items"> {
  id: string;
  project_id: string;
  project_number: string;
  project_name: string;
  client_name: string | null;
  quote_number: string;
  revision: number;
  line_items: Line[];
  untaxed_lines: number;
  currency: string;
  subtotal: string;
  tax: string;
  total: string;
  status: QuoteStatus;
  expired: boolean;
  sent_at: string | null;
  sent_by: PersonRef | null;
  decided_at: string | null;
  decided_by_name: string | null;
  decision_source: "portal" | "recorded" | null;
  decision_comment: string | null;
  decision_statement: string | null;
  decision_reference: string | null;
  created_by: PersonRef | null;
  created_at: string;
}

export interface ProjectQuotes {
  quotes: Quote[];
  tax_rates: TaxRate[];
  credit_balance: number;
  credits_per_project: number | null;
  send_blockers: string[];
}

export interface QuoteSummary {
  id: string;
  project_id: string;
  project_number: string;
  project_name: string;
  client_name: string | null;
  quote_number: string;
  revision: number;
  title: string;
  currency: string;
  total: string;
  valid_until: string;
  status: QuoteStatus;
  expired: boolean;
  created_at: string;
}

export interface PortalQuote {
  id: string;
  project_name: string;
  project_number: string;
  quote_number: string;
  revision: number;
  title: string;
  scope_summary: string;
  deliverables: string[];
  assumptions: string[];
  exclusions: string[];
  line_items: Line[];
  currency: string;
  subtotal: string;
  tax: string;
  total: string;
  valid_until: string;
  status: QuoteStatus;
  expired: boolean;
  sent_at: string | null;
  decided_at: string | null;
  decided_by_name: string | null;
  decision_comment: string | null;
  approve_statement: string;
  decline_statement: string;
}

export interface RecordDecisionInput {
  decision: "approved" | "declined";
  decided_by_name: string;
  reference: string;
  comment: string;
  confirm: boolean;
}

const org = (orgId: string) => `/api/v1/organizations/${orgId}`;
const pq = (orgId: string, projectId: string) => `${org(orgId)}/projects/${projectId}/quotes`;

export const quotesApi = {
  taxRates: async (orgId: string) => (await apiGet<TaxRate[]>(`${org(orgId)}/tax-rates`)).data,
  createTaxRate: (orgId: string, body: TaxRateInput) =>
    apiPost<TaxRate>(`${org(orgId)}/tax-rates`, body),
  retireTaxRate: (orgId: string, id: string) =>
    apiPost<TaxRate>(`${org(orgId)}/tax-rates/${id}/retire`),
  list: async (orgId: string) => (await apiGet<QuoteSummary[]>(`${org(orgId)}/quotes`)).data,
  project: async (orgId: string, projectId: string) =>
    (await apiGet<ProjectQuotes>(pq(orgId, projectId))).data,
  create: (orgId: string, projectId: string, body: QuoteInput) =>
    apiPost<ProjectQuotes>(pq(orgId, projectId), body),
  update: (orgId: string, projectId: string, id: string, body: QuoteInput) =>
    apiPut<ProjectQuotes>(`${pq(orgId, projectId)}/${id}`, body),
  remove: (orgId: string, projectId: string, id: string) =>
    apiDelete(`${pq(orgId, projectId)}/${id}`),
  act: (orgId: string, projectId: string, id: string, action: "send" | "withdraw" | "revise") =>
    apiPost<ProjectQuotes>(`${pq(orgId, projectId)}/${id}/${action}`),
  record: (orgId: string, projectId: string, id: string, body: RecordDecisionInput) =>
    apiPost<ProjectQuotes>(`${pq(orgId, projectId)}/${id}/decision`, body),
  portal: async (orgId: string) =>
    (await apiGet<PortalQuote[]>(`${org(orgId)}/portal/quotes`)).data,
  portalDecide: (
    orgId: string,
    id: string,
    body: { decision: "approved" | "declined"; comment: string; confirm_statement: boolean },
  ) => apiPost<PortalQuote[]>(`${org(orgId)}/portal/quotes/${id}/decision`, body),
};

export const QUOTE_STATUS_LABELS: Record<QuoteStatus, string> = {
  draft: "Draft",
  sent: "Waiting for client",
  approved: "Approved by client",
  declined: "Declined by client",
  withdrawn: "Withdrawn",
  superseded: "Replaced by a newer revision",
};

export const quoteStatusText = (q: { status: QuoteStatus; expired: boolean }) =>
  q.expired ? "Expired" : QUOTE_STATUS_LABELS[q.status];

export const money = (amount: string, currency: string) =>
  new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
    style: "currency",
    currency,
  }).format(Number(amount));
