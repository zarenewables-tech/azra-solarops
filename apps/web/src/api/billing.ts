import { apiDelete, apiGet, apiPost, apiPut, apiUrl } from "./client";
import type { PersonRef } from "./projects";

/** Mirrors apps/api/azra_api/billing/schemas.py. */

export type PlanStatus = "draft" | "active" | "retired";
export type BillingInterval = "month" | "year";
export type CreditEvent =
  "plan_grant" | "purchase" | "adjustment" | "project_charge" | "revision_charge" | "refund";

export interface PlanInput {
  plan_code: string;
  market_country: "IN" | "US";
  name: string;
  description: string;
  billing_interval: BillingInterval;
  base_price: string;
  currency: string;
  price_includes_tax: boolean;
  included_seats: number;
  included_credits: number;
  credits_per_project: number;
  credits_per_revision: number;
  effective_from: string;
  effective_to: string | null;
}

export interface Plan extends PlanInput {
  id: string;
  version: number;
  status: PlanStatus;
  feature_limits: Record<string, unknown>;
  created_at: string;
}

export interface Subscription {
  id: string;
  plan: Plan;
  provider: string;
  status: "active" | "past_due" | "cancelled";
  period_start: string;
  period_end: string;
  cancel_at_period_end: boolean;
  cancelled_at: string | null;
}

export interface LedgerEntry {
  id: string;
  entry_number: number;
  event_type: CreditEvent;
  credit_delta: number;
  balance_after: number;
  description: string;
  project_id: string | null;
  project_number: string | null;
  revision_code: string | null;
  provider_reference: string | null;
  created_by: PersonRef | null;
  created_at: string;
  refunded: boolean;
}

export interface Billing {
  organization_id: string;
  organization_name: string;
  registration_country: string;
  subscription: Subscription | null;
  balance: number;
  charging: string;
  entries: LedgerEntry[];
  has_more_entries: boolean;
  reconciliation: {
    ok: boolean;
    entries: number;
    total_delta: number;
    balance: number;
    problems: string[];
  };
}

export interface LedgerPage {
  entries: LedgerEntry[];
  has_more: boolean;
}

export interface OrgBillingSummary {
  organization_id: string;
  organization_name: string;
  registration_country: string;
  plan_name: string | null;
  subscription_status: Subscription["status"] | null;
  balance: number;
}

export interface CreditInput {
  event_type: "adjustment" | "purchase";
  credit_delta: number;
  description: string;
  provider_reference: string | null;
  idempotency_key: string;
}

export interface InvoiceLineInput {
  description: string;
  quantity: string;
  unit_price: string;
}

export interface InvoiceInput {
  description: string;
  line_items: InvoiceLineInput[];
  tax_percent: string;
  tax_note: string;
  credits_to_grant: number;
  due_date: string;
}

export interface Invoice {
  id: string;
  organization_id: string;
  organization_name: string;
  invoice_number: string | null;
  description: string;
  line_items: (InvoiceLineInput & { amount: string })[];
  currency: string;
  subtotal: string;
  tax_percent: string;
  tax_note: string;
  tax: string;
  total: string;
  credits_to_grant: number;
  status: "draft" | "issued" | "paid" | "void";
  issued_at: string | null;
  due_date: string;
  provider: "manual" | "razorpay" | "stripe";
  online_payment: boolean;
  checkout_url: string | null;
  paid_at: string | null;
  payment_reference: string | null;
  voided_at: string | null;
  void_reason: string | null;
  created_at: string;
}

export interface BillingEvent {
  id: string;
  provider: string;
  event_id: string;
  event_type: string;
  status: "processed" | "ignored" | "needs_review";
  detail: string;
  organization_id: string | null;
  invoice_id: string | null;
  invoice_number: string | null;
  received_at: string;
}

const admin = "/api/v1/admin/billing/organizations";
const adminBilling = "/api/v1/admin/billing";

export const billingApi = {
  plans: async () => (await apiGet<Plan[]>("/api/v1/billing/plans")).data,
  createPlan: (body: PlanInput) => apiPost<Plan>("/api/v1/billing/plans", body),
  updatePlan: (id: string, body: PlanInput) => apiPut<Plan>(`/api/v1/billing/plans/${id}`, body),
  publishPlan: (id: string) => apiPost<Plan>(`/api/v1/billing/plans/${id}/publish`),
  retirePlan: (id: string) => apiPost<Plan>(`/api/v1/billing/plans/${id}/retire`),
  billing: async (orgId: string) =>
    (await apiGet<Billing>(`/api/v1/organizations/${orgId}/billing`)).data,
  ledger: async (orgId: string, before: number) =>
    (
      await apiGet<LedgerPage>(
        `/api/v1/organizations/${orgId}/billing/ledger?before=${String(before)}`,
      )
    ).data,
  adminLedger: async (orgId: string, before: number) =>
    (await apiGet<LedgerPage>(`${admin}/${orgId}/ledger?before=${String(before)}`)).data,
  organizations: async () => (await apiGet<OrgBillingSummary[]>(admin)).data,
  organization: async (orgId: string) => (await apiGet<Billing>(`${admin}/${orgId}`)).data,
  subscribe: (orgId: string, planId: string, periodStart: string) =>
    apiPost<Billing>(`${admin}/${orgId}/subscription`, {
      plan_id: planId,
      period_start: periodStart,
    }),
  renew: (orgId: string) => apiPost<Billing>(`${admin}/${orgId}/subscription/renew`),
  cancel: (orgId: string) => apiPost<Billing>(`${admin}/${orgId}/subscription/cancel`),
  credits: (orgId: string, body: CreditInput) =>
    apiPost<Billing>(`${admin}/${orgId}/credits`, body),
  invoices: async (orgId: string) =>
    (await apiGet<Invoice[]>(`/api/v1/organizations/${orgId}/billing/invoices`)).data,
  pay: (orgId: string, id: string) =>
    apiPost<{ checkout_url: string }>(`/api/v1/organizations/${orgId}/billing/invoices/${id}/pay`),
  adminInvoices: async (orgId: string) =>
    (await apiGet<Invoice[]>(`${admin}/${orgId}/invoices`)).data,
  createInvoice: (orgId: string, body: InvoiceInput) =>
    apiPost<Invoice>(`${admin}/${orgId}/invoices`, body),
  deleteInvoice: (id: string) => apiDelete(`${adminBilling}/invoices/${id}`),
  issueInvoice: (id: string) => apiPost<Invoice>(`${adminBilling}/invoices/${id}/issue`),
  markPaid: (id: string, reference: string) =>
    apiPost<Invoice>(`${adminBilling}/invoices/${id}/mark-paid`, { reference }),
  voidInvoice: (id: string, reason: string) =>
    apiPost<Invoice>(`${adminBilling}/invoices/${id}/void`, { reason }),
  events: async () => (await apiGet<BillingEvent[]>(`${adminBilling}/events`)).data,
  providers: async () =>
    (await apiGet<{ razorpay: boolean; stripe: boolean }>(`${adminBilling}/payment-providers`))
      .data,
  exportUrl: () => apiUrl(`${adminBilling}/invoices.csv`),
  refund: (orgId: string, entryId: string, reason: string) =>
    apiPost<Billing>(`${admin}/${orgId}/credits/${entryId}/refund`, { reason }),
};

export const CREDIT_EVENT_LABELS: Record<CreditEvent, string> = {
  plan_grant: "Included with plan",
  purchase: "Credits bought",
  adjustment: "Correction by Azra",
  project_charge: "Project started engineering",
  revision_charge: "Revision outside original scope",
  refund: "Refund",
};

export const formatPrice = (p: Pick<Plan, "base_price" | "currency" | "billing_interval">) =>
  `${new Intl.NumberFormat(p.currency === "INR" ? "en-IN" : "en-US", {
    style: "currency",
    currency: p.currency,
  }).format(Number(p.base_price))} per ${p.billing_interval}`;

export const INVOICE_STATUS_LABELS: Record<Invoice["status"], string> = {
  draft: "Draft",
  issued: "Waiting for payment",
  paid: "Paid",
  void: "Void",
};

export const money = (amount: string, currency: string) =>
  new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
    style: "currency",
    currency,
  }).format(Number(amount));
