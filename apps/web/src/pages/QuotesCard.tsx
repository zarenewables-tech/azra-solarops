import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  quotesApi,
  quoteStatusText,
  money,
  type LineInput,
  type ProjectQuotes,
  type Quote,
  type QuoteInput,
  type RecordDecisionInput,
  type TaxRate,
} from "../api/quotes";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { QuoteView } from "./quoteParts";

const lines = (text: string) =>
  text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

const EMPTY_LINE: LineInput = {
  description: "",
  quantity: "1",
  unit: "lot",
  unit_price: "",
  tax_rate_id: null,
};

function inDays(days: number) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function QuoteForm({
  initial,
  taxRates,
  defaultCredits,
  onSave,
  onCancel,
  busy,
  error,
}: {
  initial: Quote | null;
  taxRates: TaxRate[];
  defaultCredits: number;
  onSave: (body: QuoteInput) => void;
  onCancel: () => void;
  busy: boolean;
  error: unknown;
}) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [summary, setSummary] = useState(initial?.scope_summary ?? "");
  const [deliverables, setDeliverables] = useState(initial?.deliverables.join("\n") ?? "");
  const [assumptions, setAssumptions] = useState(initial?.assumptions.join("\n") ?? "");
  const [exclusions, setExclusions] = useState(initial?.exclusions.join("\n") ?? "");
  const [items, setItems] = useState<LineInput[]>(
    initial?.line_items.map((l) => ({
      description: l.description,
      quantity: l.quantity,
      unit: l.unit,
      unit_price: l.unit_price,
      tax_rate_id: l.tax_rate_id,
    })) ?? [{ ...EMPTY_LINE }],
  );
  const [credits, setCredits] = useState(initial?.credits_required ?? defaultCredits);
  const [validUntil, setValidUntil] = useState(initial?.valid_until ?? inDays(30));
  const setItem = (i: number, patch: Partial<LineInput>) => {
    setItems((all) => all.map((l, n) => (n === i ? { ...l, ...patch } : l)));
  };
  return (
    <form
      aria-label={initial ? `Edit quote ${initial.quote_number}` : "New quote"}
      className="space-y-3 rounded-md border border-slate-300 bg-slate-50 p-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        onSave({
          title,
          scope_summary: summary,
          deliverables: lines(deliverables),
          assumptions: lines(assumptions),
          exclusions: lines(exclusions),
          line_items: items,
          credits_required: credits,
          valid_until: validUntil,
        });
      }}
    >
      <TextField
        label="Quote title"
        value={title}
        onChange={(e) => {
          setTitle(e.target.value);
        }}
      />
      <TextAreaField
        label="Scope summary"
        value={summary}
        onChange={(e) => {
          setSummary(e.target.value);
        }}
      />
      <div className="grid gap-3 md:grid-cols-3">
        <TextAreaField
          label="Deliverables"
          hint="One per line."
          value={deliverables}
          onChange={(e) => {
            setDeliverables(e.target.value);
          }}
        />
        <TextAreaField
          label="Assumptions"
          hint="One per line."
          value={assumptions}
          onChange={(e) => {
            setAssumptions(e.target.value);
          }}
        />
        <TextAreaField
          label="Exclusions"
          hint="One per line."
          value={exclusions}
          onChange={(e) => {
            setExclusions(e.target.value);
          }}
        />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Fee lines</legend>
        {taxRates.length === 0 ? (
          <p className="text-xs text-slate-600">
            No tax rate is set up for this project's country, so no tax is added. Admins add the
            organisation's tax rates on the Quotes page.
          </p>
        ) : null}
        {items.map((l, i) => (
          <div
            key={i}
            role="group"
            aria-label={`Fee line ${String(i + 1)}`}
            className="grid items-end gap-2 sm:grid-cols-6"
          >
            <TextField
              className="sm:col-span-2"
              label="Item"
              value={l.description}
              onChange={(e) => {
                setItem(i, { description: e.target.value });
              }}
            />
            <TextField
              label="Quantity"
              inputMode="decimal"
              value={l.quantity}
              onChange={(e) => {
                setItem(i, { quantity: e.target.value });
              }}
            />
            <TextField
              label="Unit"
              value={l.unit}
              onChange={(e) => {
                setItem(i, { unit: e.target.value });
              }}
            />
            <TextField
              label="Unit price"
              inputMode="decimal"
              value={l.unit_price}
              onChange={(e) => {
                setItem(i, { unit_price: e.target.value });
              }}
            />
            <div className="flex items-end gap-2">
              <SelectField
                label="Tax"
                value={l.tax_rate_id ?? ""}
                onChange={(v) => {
                  setItem(i, { tax_rate_id: v || null });
                }}
                options={[
                  { value: "", label: "No tax" },
                  ...taxRates.map((r) => ({
                    value: r.id,
                    label: `${r.name} (${r.rate_percent}%)`,
                  })),
                ]}
              />
              <Button
                variant="secondary"
                aria-label={`Remove fee line ${String(i + 1)}`}
                onClick={() => {
                  setItems((all) => all.filter((_, n) => n !== i));
                }}
              >
                Remove
              </Button>
            </div>
          </div>
        ))}
        <Button
          variant="secondary"
          onClick={() => {
            setItems((all) => [...all, { ...EMPTY_LINE }]);
          }}
        >
          Add fee line
        </Button>
        <p className="text-xs text-slate-600">
          Amounts, tax and totals are calculated by the server when you save.
        </p>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label="Project credits needed"
          hint="Shown to your team only. Credits are used when engineering starts."
          type="number"
          min={0}
          value={String(credits)}
          onChange={(e) => {
            setCredits(Number(e.target.value));
          }}
        />
        <TextField
          label="Valid until"
          type="date"
          value={validUntil}
          onChange={(e) => {
            setValidUntil(e.target.value);
          }}
        />
      </div>
      {error ? <Alert tone="error">{errorText(error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" busy={busy}>
          Save draft
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function RecordDecision({
  quote,
  onSave,
  onCancel,
  busy,
  error,
}: {
  quote: Quote;
  onSave: (body: RecordDecisionInput) => void;
  onCancel: () => void;
  busy: boolean;
  error: unknown;
}) {
  const [form, setForm] = useState<RecordDecisionInput>({
    decision: "approved",
    decided_by_name: "",
    reference: "",
    comment: "",
    confirm: false,
  });
  return (
    <form
      aria-label={`Record client decision on ${quote.quote_number}`}
      className="space-y-3 rounded-md border border-slate-300 bg-slate-50 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(form);
      }}
    >
      <p className="text-sm">
        Use this when the client approved or declined outside the software, for example by purchase
        order or signed letter.
      </p>
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField
          label="Client decision"
          value={form.decision}
          onChange={(v) => {
            setForm((f) => ({ ...f, decision: v as RecordDecisionInput["decision"] }));
          }}
          options={[
            { value: "approved", label: "Approved" },
            { value: "declined", label: "Declined" },
          ]}
        />
        <TextField
          label="Decided by (client's name)"
          value={form.decided_by_name}
          onChange={(e) => {
            setForm((f) => ({ ...f, decided_by_name: e.target.value }));
          }}
        />
        <TextField
          label="Purchase order, email or letter reference"
          value={form.reference}
          onChange={(e) => {
            setForm((f) => ({ ...f, reference: e.target.value }));
          }}
        />
      </div>
      <TextAreaField
        label="Comment (optional)"
        value={form.comment}
        onChange={(e) => {
          setForm((f) => ({ ...f, comment: e.target.value }));
        }}
      />
      <CheckboxField
        label="I hold the client's written decision with this reference."
        checked={form.confirm}
        onChange={(v) => {
          setForm((f) => ({ ...f, confirm: v }));
        }}
      />
      {error ? <Alert tone="error">{errorText(error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" busy={busy} disabled={!form.confirm}>
          Record decision
        </Button>
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function statusTone(q: Quote) {
  if (q.expired) return "warning" as const;
  if (q.status === "approved") return "success" as const;
  if (q.status === "declined") return "danger" as const;
  if (q.status === "sent") return "warning" as const;
  return "neutral" as const;
}

/** APP-26 Quotes & scope on the project page (ADR 0016). */
export function QuotesCard({ projectId }: { projectId: string }) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const key = ["quotes", orgId, projectId];
  const data = useQuery({
    queryKey: key,
    queryFn: () => quotesApi.project(orgId, projectId),
    enabled: Boolean(orgId),
  });
  const [editing, setEditing] = useState<Quote | "new" | null>(null);
  const [recording, setRecording] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const done = (out: ProjectQuotes) => {
    qc.setQueryData(key, out);
    setEditing(null);
    setRecording(null);
  };
  const save = useMutation({
    mutationFn: (body: QuoteInput) =>
      editing && editing !== "new"
        ? quotesApi.update(orgId, projectId, editing.id, body)
        : quotesApi.create(orgId, projectId, body),
    onSuccess: done,
  });
  const act = useMutation({
    mutationFn: ({ q, action }: { q: Quote; action: "send" | "withdraw" | "revise" }) =>
      quotesApi.act(orgId, projectId, q.id, action),
    onSuccess: done,
  });
  const remove = useMutation({
    mutationFn: (q: Quote) => quotesApi.remove(orgId, projectId, q.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const record = useMutation({
    mutationFn: ({ q, body }: { q: Quote; body: RecordDecisionInput }) =>
      quotesApi.record(orgId, projectId, q.id, body),
    onSuccess: done,
  });
  if (!can("quotes.read")) return null;
  const manage = can("quotes.manage");
  const d = data.data;
  return (
    <Card
      title="Quotes and scope"
      actions={
        manage && d && editing === null ? (
          <Button
            onClick={() => {
              save.reset();
              setEditing("new");
            }}
          >
            New quote
          </Button>
        ) : null
      }
    >
      {data.isPending ? <p className="text-sm text-slate-600">Loading quotes…</p> : null}
      {data.isError ? <Alert tone="error">{errorText(data.error)}</Alert> : null}
      {d ? (
        <div className="space-y-4">
          <p className="text-sm text-slate-600">
            {d.credits_per_project === null
              ? "Your organisation has no plan, so starting engineering uses no project credits."
              : `Starting engineering on a project uses ${String(d.credits_per_project)} credit(s). Your organisation has ${String(d.credit_balance)}.`}{" "}
            A quote approval is commercial only; it is not an engineering, permit or authority
            approval.
          </p>
          {manage && d.send_blockers.length > 0 ? (
            <Alert tone="warning">{d.send_blockers.join(" ")}</Alert>
          ) : null}
          {editing !== null ? (
            <QuoteForm
              key={editing === "new" ? "new" : editing.id}
              initial={editing === "new" ? null : editing}
              taxRates={d.tax_rates}
              defaultCredits={d.credits_per_project ?? 0}
              busy={save.isPending}
              error={save.error}
              onSave={(body) => {
                save.mutate(body);
              }}
              onCancel={() => {
                setEditing(null);
              }}
            />
          ) : null}
          {act.isError ? <Alert tone="error">{errorText(act.error)}</Alert> : null}
          {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
          {d.quotes.length === 0 ? (
            <p className="text-sm text-slate-600">No quotes for this project yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {d.quotes.map((q) => (
                <li key={q.id} className="space-y-2 py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-medium">
                        {q.quote_number} rev {q.revision} · {q.title}
                      </p>
                      <p className="text-sm text-slate-600">
                        {money(q.total, q.currency)} · valid until {q.valid_until} ·{" "}
                        {q.credits_required} credit(s)
                        {q.client_name ? ` · ${q.client_name}` : ""}
                      </p>
                    </div>
                    <Badge tone={statusTone(q)}>{quoteStatusText(q)}</Badge>
                  </div>
                  {q.decision_statement ? (
                    <p className="text-sm">
                      {q.decision_statement}
                      {q.decision_comment ? ` Comment: ${q.decision_comment}` : ""}
                    </p>
                  ) : null}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="secondary"
                      aria-expanded={open === q.id}
                      onClick={() => {
                        setOpen(open === q.id ? null : q.id);
                      }}
                    >
                      {open === q.id ? "Hide details" : "Show details"}
                    </Button>
                    {manage && q.status === "draft" ? (
                      <>
                        <Button
                          variant="secondary"
                          onClick={() => {
                            save.reset();
                            setEditing(q);
                          }}
                        >
                          Edit
                        </Button>
                        <Button
                          busy={act.isPending}
                          disabled={d.send_blockers.length > 0}
                          onClick={() => {
                            act.mutate({ q, action: "send" });
                          }}
                        >
                          Send to client
                        </Button>
                        <Button
                          variant="secondary"
                          busy={remove.isPending}
                          onClick={() => {
                            remove.mutate(q);
                          }}
                        >
                          Delete draft
                        </Button>
                      </>
                    ) : null}
                    {manage && q.status === "sent" ? (
                      <>
                        <Button
                          variant="secondary"
                          onClick={() => {
                            record.reset();
                            setRecording(q.id);
                          }}
                        >
                          Record client decision
                        </Button>
                        <Button
                          variant="secondary"
                          busy={act.isPending}
                          onClick={() => {
                            act.mutate({ q, action: "withdraw" });
                          }}
                        >
                          Withdraw
                        </Button>
                      </>
                    ) : null}
                    {manage && ["sent", "declined", "withdrawn"].includes(q.status) ? (
                      <Button
                        variant="secondary"
                        busy={act.isPending}
                        onClick={() => {
                          act.mutate({ q, action: "revise" });
                        }}
                      >
                        Revise
                      </Button>
                    ) : null}
                  </div>
                  {recording === q.id ? (
                    <RecordDecision
                      quote={q}
                      busy={record.isPending}
                      error={record.error}
                      onSave={(body) => {
                        record.mutate({ q, body });
                      }}
                      onCancel={() => {
                        setRecording(null);
                      }}
                    />
                  ) : null}
                  {open === q.id ? <QuoteView quote={q} /> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </Card>
  );
}
