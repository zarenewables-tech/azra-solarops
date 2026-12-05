import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  billingApi,
  INVOICE_STATUS_LABELS,
  money,
  type Invoice,
  type InvoiceInput,
} from "../api/billing";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, TextAreaField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

export const NOT_A_TAX_INVOICE =
  "This is a payment request from Azra. The tax invoice is issued from Azra's accounting system.";

function tone(inv: Invoice) {
  if (inv.status === "paid") return "success" as const;
  if (inv.status === "issued") return "warning" as const;
  return "neutral" as const;
}

function InvoiceSummary({ inv }: { inv: Invoice }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <p className="font-medium">
          {inv.invoice_number ?? "Draft"} · {inv.description}
        </p>
        <p className="text-sm text-slate-600">
          {money(inv.subtotal, inv.currency)}
          {Number(inv.tax) > 0
            ? ` + tax ${inv.tax_percent}% (${inv.tax_note}) ${money(inv.tax, inv.currency)}`
            : " · no tax added"}{" "}
          = <span className="font-medium">{money(inv.total, inv.currency)}</span> · due{" "}
          {inv.due_date}
          {inv.credits_to_grant > 0 ? ` · ${String(inv.credits_to_grant)} credits when paid` : ""}
        </p>
        {inv.status === "paid" ? (
          <p className="text-sm text-slate-600">
            Paid {inv.paid_at ? new Date(inv.paid_at).toLocaleDateString() : ""} · reference{" "}
            {inv.payment_reference}
          </p>
        ) : null}
        {inv.status === "void" ? (
          <p className="text-sm text-slate-600">Void: {inv.void_reason}</p>
        ) : null}
      </div>
      <Badge tone={tone(inv)}>{INVOICE_STATUS_LABELS[inv.status]}</Badge>
    </div>
  );
}

/** The organisation's invoices; owners pay online when a provider is set up. */
export function OrgInvoices({ orgId }: { orgId: string }) {
  const { can } = useAuth();
  const invoices = useQuery({
    queryKey: ["invoices", orgId],
    queryFn: () => billingApi.invoices(orgId),
  });
  const pay = useMutation({
    mutationFn: (id: string) => billingApi.pay(orgId, id),
    onSuccess: ({ checkout_url }) => {
      window.location.assign(checkout_url);
    },
  });
  return (
    <Card title="Invoices">
      <p className="mb-3 text-sm text-slate-600">{NOT_A_TAX_INVOICE}</p>
      {invoices.isPending ? <p className="text-sm text-slate-600">Loading invoices…</p> : null}
      {invoices.isError ? <Alert tone="error">{errorText(invoices.error)}</Alert> : null}
      {pay.isError ? <Alert tone="error">{errorText(pay.error)}</Alert> : null}
      {invoices.data?.length === 0 ? (
        <p className="text-sm text-slate-600">No invoices yet.</p>
      ) : null}
      <ul className="divide-y divide-slate-100">
        {invoices.data?.map((inv) => (
          <li key={inv.id} className="space-y-2 py-3">
            <InvoiceSummary inv={inv} />
            {inv.status === "issued" ? (
              inv.online_payment && can("billing.manage") ? (
                <Button
                  busy={pay.isPending}
                  onClick={() => {
                    pay.mutate(inv.id);
                  }}
                >
                  Pay {money(inv.total, inv.currency)} online
                </Button>
              ) : (
                <p className="text-sm text-slate-600">
                  {inv.online_payment
                    ? "The organisation owner can pay this online."
                    : "Pay by bank transfer as Azra's invoice says. Azra records the payment."}
                </p>
              )
            ) : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function inDays(days: number) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function InvoiceForm({ orgId, onDone }: { orgId: string; onDone: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<InvoiceInput>({
    description: "",
    line_items: [{ description: "", quantity: "1", unit_price: "" }],
    tax_percent: "0",
    tax_note: "",
    credits_to_grant: 0,
    due_date: inDays(15),
  });
  const create = useMutation({
    mutationFn: () => billingApi.createInvoice(orgId, form),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["admin-invoices", orgId] });
      onDone();
    },
  });
  const line = form.line_items[0] ?? { description: "", quantity: "1", unit_price: "" };
  const setLine = (patch: Partial<typeof line>) => {
    setForm((f) => ({ ...f, line_items: [{ ...line, ...patch }] }));
  };
  return (
    <form
      aria-label="New invoice"
      className="grid gap-3 rounded-md border border-slate-300 bg-slate-50 p-3 sm:grid-cols-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <TextField
        className="sm:col-span-3"
        label="Invoice description"
        value={form.description}
        onChange={(e) => {
          setForm((f) => ({ ...f, description: e.target.value }));
        }}
      />
      <TextField
        label="Item"
        value={line.description}
        onChange={(e) => {
          setLine({ description: e.target.value });
        }}
      />
      <TextField
        label="Quantity"
        inputMode="decimal"
        value={line.quantity}
        onChange={(e) => {
          setLine({ quantity: e.target.value });
        }}
      />
      <TextField
        label="Unit price"
        inputMode="decimal"
        value={line.unit_price}
        onChange={(e) => {
          setLine({ unit_price: e.target.value });
        }}
      />
      <TextField
        label="Tax (%)"
        inputMode="decimal"
        value={form.tax_percent}
        onChange={(e) => {
          setForm((f) => ({ ...f, tax_percent: e.target.value }));
        }}
      />
      <TextAreaField
        className="sm:col-span-2"
        label="Tax source"
        hint="Required when tax is charged, for example your accountant's confirmation."
        rows={1}
        value={form.tax_note}
        onChange={(e) => {
          setForm((f) => ({ ...f, tax_note: e.target.value }));
        }}
      />
      <TextField
        label="Project credits added when paid"
        type="number"
        min={0}
        value={String(form.credits_to_grant)}
        onChange={(e) => {
          setForm((f) => ({ ...f, credits_to_grant: Number(e.target.value) }));
        }}
      />
      <TextField
        label="Due date"
        type="date"
        value={form.due_date}
        onChange={(e) => {
          setForm((f) => ({ ...f, due_date: e.target.value }));
        }}
      />
      {create.isError ? (
        <div className="sm:col-span-3">
          <Alert tone="error">{errorText(create.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-3">
        <Button type="submit" busy={create.isPending}>
          Save draft invoice
        </Button>
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Azra admin: one organisation's invoices (draft, issue, record payment, void). */
export function AdminInvoices({ orgId, onPaid }: { orgId: string; onPaid: () => void }) {
  const qc = useQueryClient();
  const key = ["admin-invoices", orgId];
  const invoices = useQuery({ queryKey: key, queryFn: () => billingApi.adminInvoices(orgId) });
  const [adding, setAdding] = useState(false);
  const [paying, setPaying] = useState<{ id: string; reference: string } | null>(null);
  const act = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSuccess: async () => {
      setPaying(null);
      await qc.invalidateQueries({ queryKey: key });
      onPaid();
    },
  });
  return (
    <div className="space-y-3 rounded-md border border-slate-200 p-3">
      <div className="flex items-center justify-between">
        <h4 className="font-semibold">Invoices</h4>
        {adding ? null : (
          <Button
            variant="secondary"
            onClick={() => {
              setAdding(true);
            }}
          >
            New invoice
          </Button>
        )}
      </div>
      {adding ? (
        <InvoiceForm
          orgId={orgId}
          onDone={() => {
            setAdding(false);
          }}
        />
      ) : null}
      {invoices.isError ? <Alert tone="error">{errorText(invoices.error)}</Alert> : null}
      {act.isError ? <Alert tone="error">{errorText(act.error)}</Alert> : null}
      {invoices.data?.length === 0 ? (
        <p className="text-sm text-slate-600">No invoices for this organisation.</p>
      ) : null}
      <ul className="divide-y divide-slate-100">
        {invoices.data?.map((inv) => (
          <li key={inv.id} className="space-y-2 py-3">
            <InvoiceSummary inv={inv} />
            <div className="flex flex-wrap gap-2">
              {inv.status === "draft" ? (
                <>
                  <Button
                    busy={act.isPending}
                    onClick={() => {
                      act.mutate(() => billingApi.issueInvoice(inv.id));
                    }}
                  >
                    Issue
                  </Button>
                  <Button
                    variant="secondary"
                    busy={act.isPending}
                    onClick={() => {
                      act.mutate(() => billingApi.deleteInvoice(inv.id));
                    }}
                  >
                    Delete draft
                  </Button>
                </>
              ) : null}
              {inv.status === "issued" ? (
                <>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setPaying({ id: inv.id, reference: "" });
                    }}
                  >
                    Record payment
                  </Button>
                  <Button
                    variant="secondary"
                    busy={act.isPending}
                    onClick={() => {
                      act.mutate(() =>
                        billingApi.voidInvoice(inv.id, "Voided by Azra administrator"),
                      );
                    }}
                  >
                    Void
                  </Button>
                </>
              ) : null}
            </div>
            {paying?.id === inv.id ? (
              <form
                aria-label={`Record payment for ${inv.invoice_number ?? ""}`}
                className="flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  act.mutate(() => billingApi.markPaid(inv.id, paying.reference));
                }}
              >
                <TextField
                  label="Bank or payment reference"
                  value={paying.reference}
                  onChange={(e) => {
                    setPaying({ id: inv.id, reference: e.target.value });
                  }}
                />
                <Button type="submit" busy={act.isPending} disabled={paying.reference.length < 2}>
                  Mark paid
                </Button>
              </form>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Azra admin: provider status, provider events and the accountant's export. */
export function PaymentsOverview() {
  const providers = useQuery({ queryKey: ["payment-providers"], queryFn: billingApi.providers });
  const events = useQuery({ queryKey: ["billing-events"], queryFn: billingApi.events });
  const review = events.data?.filter((e) => e.status === "needs_review") ?? [];
  return (
    <Card title="Payments">
      <div className="space-y-3 text-sm">
        {providers.data ? (
          <p>
            Razorpay (India): {providers.data.razorpay ? "set up" : "not set up"} · Stripe (US):{" "}
            {providers.data.stripe ? "set up" : "not set up"}. A provider is switched on by adding
            its keys and webhook secret to the server settings. Until then invoices are paid by bank
            transfer and recorded here.
          </p>
        ) : null}
        <p>
          <a className="underline" href={billingApi.exportUrl()}>
            Download all issued invoices (CSV)
          </a>{" "}
          for Azra's accountant. {NOT_A_TAX_INVOICE}
        </p>
        {events.isError ? <Alert tone="error">{errorText(events.error)}</Alert> : null}
        {review.length > 0 ? (
          <Alert tone="warning">
            <p className="font-semibold">
              {review.length} payment{review.length === 1 ? "" : "s"} to check
            </p>
            <ul className="ml-4 list-disc">
              {review.map((e) => (
                <li key={e.id}>
                  {e.provider} {e.event_id}
                  {e.invoice_number ? ` (${e.invoice_number})` : ""}: {e.detail}
                </li>
              ))}
            </ul>
          </Alert>
        ) : null}
        {events.data?.length === 0 ? <p>No payment notifications received yet.</p> : null}
      </div>
    </Card>
  );
}
