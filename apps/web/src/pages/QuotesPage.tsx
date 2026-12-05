import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { quotesApi, quoteStatusText, money, type TaxRateInput } from "../api/quotes";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const EMPTY_RATE: TaxRateInput = {
  code: "",
  name: "",
  country: "IN",
  rate_percent: "",
  effective_from: new Date().toISOString().slice(0, 10),
  effective_to: null,
  source_note: "",
};

function TaxRates({ orgId }: { orgId: string }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const key = ["tax-rates", orgId];
  const rates = useQuery({ queryKey: key, queryFn: () => quotesApi.taxRates(orgId) });
  const [form, setForm] = useState<TaxRateInput | null>(null);
  const create = useMutation({
    mutationFn: (body: TaxRateInput) => quotesApi.createTaxRate(orgId, body),
    onSuccess: async () => {
      setForm(null);
      await qc.invalidateQueries({ queryKey: key });
    },
  });
  const retire = useMutation({
    mutationFn: (id: string) => quotesApi.retireTaxRate(orgId, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const manage = can("tax_rates.manage");
  const set = <K extends keyof TaxRateInput>(k: K, v: TaxRateInput[K]) => {
    setForm((f) => (f ? { ...f, [k]: v } : f));
  };
  return (
    <Card
      title="Tax rates"
      actions={
        manage && form === null ? (
          <Button
            onClick={() => {
              create.reset();
              setForm(EMPTY_RATE);
            }}
          >
            Add tax rate
          </Button>
        ) : null
      }
    >
      <p className="mb-3 text-sm text-slate-600">
        The software has no built-in tax rates. Enter the rates your accountant confirmed, with
        where they come from and the dates they apply. A rate never changes once added: to change
        it, add a new rate and retire the old one. Quotes already sent keep the rate they used.
      </p>
      {form ? (
        <form
          aria-label="New tax rate"
          className="mb-4 grid gap-3 rounded-md border border-slate-300 bg-slate-50 p-3 sm:grid-cols-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate(form);
          }}
        >
          <TextField
            label="Code"
            value={form.code}
            onChange={(e) => {
              set("code", e.target.value);
            }}
          />
          <TextField
            label="Name shown on quotes"
            value={form.name}
            onChange={(e) => {
              set("name", e.target.value);
            }}
          />
          <SelectField
            label="Country"
            value={form.country}
            onChange={(v) => {
              set("country", v as TaxRateInput["country"]);
            }}
            options={[
              { value: "IN", label: "India" },
              { value: "US", label: "United States" },
            ]}
          />
          <TextField
            label="Rate (%)"
            inputMode="decimal"
            value={form.rate_percent}
            onChange={(e) => {
              set("rate_percent", e.target.value);
            }}
          />
          <TextField
            label="Applies from"
            type="date"
            value={form.effective_from}
            onChange={(e) => {
              set("effective_from", e.target.value);
            }}
          />
          <TextField
            label="Applies until (optional)"
            type="date"
            value={form.effective_to ?? ""}
            onChange={(e) => {
              set("effective_to", e.target.value || null);
            }}
          />
          <TextField
            className="sm:col-span-3"
            label="Source"
            hint="For example the notification or your accountant's confirmation."
            value={form.source_note}
            onChange={(e) => {
              set("source_note", e.target.value);
            }}
          />
          {create.isError ? (
            <div className="sm:col-span-3">
              <Alert tone="error">{errorText(create.error)}</Alert>
            </div>
          ) : null}
          <div className="flex gap-2 sm:col-span-3">
            <Button type="submit" busy={create.isPending}>
              Save tax rate
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setForm(null);
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      ) : null}
      {rates.isPending ? <p className="text-sm text-slate-600">Loading tax rates…</p> : null}
      {rates.isError ? <Alert tone="error">{errorText(rates.error)}</Alert> : null}
      {retire.isError ? <Alert tone="error">{errorText(retire.error)}</Alert> : null}
      {rates.data?.length === 0 ? (
        <p className="text-sm text-slate-600">No tax rates yet. Quotes show no tax until added.</p>
      ) : null}
      {rates.data && rates.data.length > 0 ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {rates.data.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div>
                <p className="font-medium">
                  {r.name} · {r.rate_percent}% · {r.country}
                </p>
                <p className="text-slate-600">
                  {r.code} · from {r.effective_from}
                  {r.effective_to ? ` until ${r.effective_to}` : ""} · source: {r.source_note}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={r.status === "active" ? "success" : "neutral"}>{r.status}</Badge>
                {manage && r.status === "active" ? (
                  <Button
                    variant="secondary"
                    aria-label={`Retire ${r.name}`}
                    busy={retire.isPending}
                    onClick={() => {
                      retire.mutate(r.id);
                    }}
                  >
                    Retire
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

/** APP-26: every quote of the organisation, and its tax rates. */
export function QuotesPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const quotes = useQuery({
    queryKey: ["quotes", orgId],
    queryFn: () => quotesApi.list(orgId),
    enabled: Boolean(orgId) && can("quotes.read"),
  });
  if (!can("quotes.read")) {
    return <Alert tone="error">You don't have access to quotes.</Alert>;
  }
  return (
    <>
      <h1 className="text-2xl font-semibold">Quotes</h1>
      <Card title="All quotes">
        <p className="mb-3 text-sm text-slate-600">
          Quotes are made on each project's page. A client approval of a quote is commercial only;
          it is not an engineering, permit or authority approval.
        </p>
        {quotes.isPending ? <p className="text-sm text-slate-600">Loading quotes…</p> : null}
        {quotes.isError ? <Alert tone="error">{errorText(quotes.error)}</Alert> : null}
        {quotes.data?.length === 0 ? (
          <p className="text-sm text-slate-600">No quotes yet.</p>
        ) : null}
        {quotes.data && quotes.data.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Quote</th>
                  <th className="py-2 pr-4 font-medium">Project</th>
                  <th className="py-2 pr-4 font-medium">Client</th>
                  <th className="py-2 pr-4 text-right font-medium">Total</th>
                  <th className="py-2 pr-4 font-medium">Valid until</th>
                  <th className="py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {quotes.data.map((q) => (
                  <tr key={q.id}>
                    <td className="py-2 pr-4">
                      {q.quote_number} rev {q.revision}
                      <span className="block text-slate-600">{q.title}</span>
                    </td>
                    <td className="py-2 pr-4">
                      <Link to={`/projects/${q.project_id}`} className="underline">
                        {q.project_number}
                      </Link>{" "}
                      {q.project_name}
                    </td>
                    <td className="py-2 pr-4">{q.client_name ?? "—"}</td>
                    <td className="py-2 pr-4 text-right">{money(q.total, q.currency)}</td>
                    <td className="py-2 pr-4">{q.valid_until}</td>
                    <td className="py-2">{quoteStatusText(q)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Card>
      <TaxRates orgId={orgId} />
    </>
  );
}
