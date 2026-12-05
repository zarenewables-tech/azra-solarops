import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  billingApi,
  formatPrice,
  type Billing,
  type LedgerEntry,
  type Plan,
  type PlanInput,
} from "../api/billing";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { BillingSummary, LedgerHistory, Reconciliation } from "./billingParts";
import { AdminInvoices, PaymentsOverview } from "./invoiceParts";

const EMPTY_PLAN: PlanInput = {
  plan_code: "",
  market_country: "IN",
  name: "",
  description: "",
  billing_interval: "month",
  base_price: "",
  currency: "INR",
  price_includes_tax: false,
  included_seats: 0,
  included_credits: 0,
  credits_per_project: 1,
  credits_per_revision: 0,
  effective_from: new Date().toISOString().slice(0, 10),
  effective_to: null,
};

function PlanForm({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<PlanInput>(EMPTY_PLAN);
  const set = <K extends keyof PlanInput>(key: K, value: PlanInput[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
  };
  const create = useMutation({
    mutationFn: () => billingApi.createPlan(form),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["billing-plans"] });
      onDone();
    },
  });
  const num = (key: keyof PlanInput, label: string) => (
    <TextField
      label={label}
      type="number"
      min={0}
      value={String(form[key] ?? 0)}
      onChange={(e) => {
        set(key, Number(e.target.value) as never);
      }}
    />
  );
  return (
    <form
      aria-label="New plan"
      className="grid gap-3 rounded-md border border-slate-300 bg-slate-50 p-3 sm:grid-cols-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <TextField
        label="Plan code"
        hint="Lower case, for example starter. A new version of an existing code replaces its price."
        value={form.plan_code}
        onChange={(e) => {
          set("plan_code", e.target.value);
        }}
      />
      <TextField
        label="Name"
        value={form.name}
        onChange={(e) => {
          set("name", e.target.value);
        }}
      />
      <SelectField
        label="Market"
        value={form.market_country}
        onChange={(v) => {
          const country = v as "IN" | "US";
          setForm((f) => ({
            ...f,
            market_country: country,
            currency: country === "IN" ? "INR" : "USD",
          }));
        }}
        options={[
          { value: "IN", label: "India (INR)" },
          { value: "US", label: "United States (USD)" },
        ]}
      />
      <TextField
        label={`Price (${form.currency})`}
        inputMode="decimal"
        value={form.base_price}
        onChange={(e) => {
          set("base_price", e.target.value);
        }}
      />
      <SelectField
        label="Billed every"
        value={form.billing_interval}
        onChange={(v) => {
          set("billing_interval", v as PlanInput["billing_interval"]);
        }}
        options={[
          { value: "month", label: "Month" },
          { value: "year", label: "Year" },
        ]}
      />
      <CheckboxField
        label="Price includes tax"
        checked={form.price_includes_tax}
        onChange={(v) => {
          set("price_includes_tax", v);
        }}
      />
      {num("included_seats", "Included seats")}
      {num("included_credits", "Credits included each period")}
      {num("credits_per_project", "Credits when a project starts engineering")}
      {num("credits_per_revision", "Credits for a revision outside scope")}
      <TextField
        label="Offered from"
        type="date"
        value={form.effective_from}
        onChange={(e) => {
          set("effective_from", e.target.value);
        }}
      />
      <TextField
        label="Offered until (optional)"
        type="date"
        value={form.effective_to ?? ""}
        onChange={(e) => {
          set("effective_to", e.target.value || null);
        }}
      />
      {create.isError ? (
        <div className="sm:col-span-3">
          <Alert tone="error">{errorText(create.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-3">
        <Button type="submit" busy={create.isPending}>
          Save draft plan
        </Button>
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Plans() {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: billingApi.plans });
  const act = useMutation({
    mutationFn: ({ plan, action }: { plan: Plan; action: "publish" | "retire" }) =>
      action === "publish" ? billingApi.publishPlan(plan.id) : billingApi.retirePlan(plan.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["billing-plans"] }),
  });
  return (
    <Card
      title="Plans"
      actions={
        adding ? null : (
          <Button
            onClick={() => {
              setAdding(true);
            }}
          >
            New plan
          </Button>
        )
      }
    >
      <p className="mb-3 text-sm text-slate-600">
        Prices and credits are data, not code. A draft can be edited; once offered a plan never
        changes. To change a price, add a new version of the same plan code and retire the old one.
        Organisations keep the version they were given.
      </p>
      {adding ? (
        <PlanForm
          onDone={() => {
            setAdding(false);
          }}
        />
      ) : null}
      {plans.isPending ? <p className="text-sm text-slate-600">Loading plans…</p> : null}
      {plans.isError ? <Alert tone="error">{errorText(plans.error)}</Alert> : null}
      {plans.data?.length === 0 ? (
        <p className="text-sm text-slate-600">No plans yet. Nothing is charged until one exists.</p>
      ) : null}
      {act.isError ? <Alert tone="error">{errorText(act.error)}</Alert> : null}
      {plans.data && plans.data.length > 0 ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Plan</th>
                <th className="py-2 pr-4 font-medium">Market</th>
                <th className="py-2 pr-4 font-medium">Price</th>
                <th className="py-2 pr-4 font-medium">Credits</th>
                <th className="py-2 pr-4 font-medium">Offered</th>
                <th className="py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {plans.data.map((p) => (
                <tr key={p.id}>
                  <td className="py-2 pr-4">
                    {p.name}
                    <span className="block font-mono text-xs text-slate-500">
                      {p.plan_code} v{p.version}
                    </span>
                  </td>
                  <td className="py-2 pr-4">{p.market_country}</td>
                  <td className="py-2 pr-4">
                    {formatPrice(p)}
                    {p.price_includes_tax ? " incl. tax" : " + tax"}
                  </td>
                  <td className="py-2 pr-4">
                    {p.included_credits} included · {p.credits_per_project} per project ·{" "}
                    {p.credits_per_revision} per extra revision
                  </td>
                  <td className="py-2 pr-4">
                    {p.effective_from}
                    {p.effective_to ? ` to ${p.effective_to}` : " onwards"}
                  </td>
                  <td className="space-x-2 py-2">
                    <Badge tone={p.status === "active" ? "success" : "neutral"}>{p.status}</Badge>
                    {p.status === "draft" ? (
                      <Button
                        variant="secondary"
                        aria-label={`Offer ${p.name}`}
                        busy={act.isPending}
                        onClick={() => {
                          act.mutate({ plan: p, action: "publish" });
                        }}
                      >
                        Offer
                      </Button>
                    ) : null}
                    {p.status === "active" ? (
                      <Button
                        variant="secondary"
                        aria-label={`Retire ${p.name}`}
                        busy={act.isPending}
                        onClick={() => {
                          act.mutate({ plan: p, action: "retire" });
                        }}
                      >
                        Retire
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}

function OrganisationBilling({ orgId }: { orgId: string }) {
  const qc = useQueryClient();
  const key = ["admin-billing", orgId];
  const billing = useQuery({ queryKey: key, queryFn: () => billingApi.organization(orgId) });
  const plans = useQuery({ queryKey: ["billing-plans"], queryFn: billingApi.plans });
  const [planId, setPlanId] = useState("");
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const [credit, setCredit] = useState({
    event_type: "purchase" as "purchase" | "adjustment",
    credit_delta: 0,
    description: "",
    provider_reference: "",
  });
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID());
  const done = async (b: Billing) => {
    qc.setQueryData(key, b);
    await qc.invalidateQueries({ queryKey: ["admin-billing-orgs"] });
  };
  const action = useMutation({
    mutationFn: (fn: () => Promise<Billing>) => fn(),
    onSuccess: done,
  });
  if (billing.isPending) return <p className="text-sm text-slate-600">Loading…</p>;
  if (billing.isError) return <Alert tone="error">{errorText(billing.error)}</Alert>;
  const b = billing.data;
  const offered = (plans.data ?? []).filter(
    (p) => p.status === "active" && p.market_country === b.registration_country,
  );
  return (
    <section className="space-y-4" aria-label={`Billing for ${b.organization_name}`}>
      <h3 className="text-lg font-semibold">{b.organization_name}</h3>
      <BillingSummary billing={b} />
      {action.isError ? <Alert tone="error">{errorText(action.error)}</Alert> : null}
      {b.subscription ? (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            busy={action.isPending}
            onClick={() => {
              action.mutate(() => billingApi.renew(orgId));
            }}
          >
            Start next period
          </Button>
          <Button
            variant="secondary"
            busy={action.isPending}
            onClick={() => {
              action.mutate(() => billingApi.cancel(orgId));
            }}
          >
            Cancel plan
          </Button>
        </div>
      ) : (
        <form
          aria-label="Start a plan"
          className="grid items-end gap-3 sm:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate(() => billingApi.subscribe(orgId, planId, start));
          }}
        >
          <SelectField
            label="Plan"
            value={planId}
            onChange={setPlanId}
            options={[
              { value: "", label: offered.length ? "Choose a plan" : "No plan offered here" },
              ...offered.map((p) => ({
                value: p.id,
                label: `${p.name} v${String(p.version)} (${formatPrice(p)})`,
              })),
            ]}
          />
          <TextField
            label="First period starts"
            type="date"
            value={start}
            onChange={(e) => {
              setStart(e.target.value);
            }}
          />
          <Button type="submit" disabled={!planId} busy={action.isPending}>
            Start plan
          </Button>
        </form>
      )}
      <form
        aria-label="Add or correct credits"
        className="grid items-end gap-3 rounded-md border border-slate-200 p-3 sm:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          action.mutate(async () => {
            const out = await billingApi.credits(orgId, {
              ...credit,
              provider_reference: credit.provider_reference || null,
              idempotency_key: requestKey,
            });
            setRequestKey(crypto.randomUUID());
            setCredit((c) => ({ ...c, credit_delta: 0, description: "", provider_reference: "" }));
            return out;
          });
        }}
      >
        <SelectField
          label="Type"
          value={credit.event_type}
          onChange={(v) => {
            setCredit((c) => ({ ...c, event_type: v as "purchase" | "adjustment" }));
          }}
          options={[
            { value: "purchase", label: "Credits bought" },
            { value: "adjustment", label: "Correction" },
          ]}
        />
        <TextField
          label="Credits (+ or −)"
          type="number"
          value={String(credit.credit_delta)}
          onChange={(e) => {
            setCredit((c) => ({ ...c, credit_delta: Number(e.target.value) }));
          }}
        />
        <TextField
          label="Reason"
          value={credit.description}
          onChange={(e) => {
            setCredit((c) => ({ ...c, description: e.target.value }));
          }}
        />
        <TextField
          label="Payment or invoice reference"
          value={credit.provider_reference}
          onChange={(e) => {
            setCredit((c) => ({ ...c, provider_reference: e.target.value }));
          }}
        />
        <div className="sm:col-span-4">
          <Button type="submit" busy={action.isPending} disabled={credit.credit_delta === 0}>
            Record credits
          </Button>
        </div>
      </form>
      <AdminInvoices
        orgId={orgId}
        onPaid={() => {
          void qc.invalidateQueries({ queryKey: key });
        }}
      />
      <Reconciliation billing={b} />
      <LedgerHistory
        billing={b}
        loadOlder={(before) => billingApi.adminLedger(orgId, before)}
        onRefund={(e: LedgerEntry) => {
          action.mutate(() =>
            billingApi.refund(orgId, e.id, `Refund of entry ${String(e.entry_number)}`),
          );
        }}
      />
    </section>
  );
}

/** Azra's platform administrators: plans, and each organisation's plan and credits. */
export function BillingAdminPage() {
  const { me } = useAuth();
  const isAdmin = me?.user.is_platform_admin ?? false;
  const [selected, setSelected] = useState("");
  const orgs = useQuery({
    queryKey: ["admin-billing-orgs"],
    queryFn: billingApi.organizations,
    enabled: isAdmin,
  });
  if (!isAdmin) return <Alert tone="error">Platform administrators only.</Alert>;
  return (
    <>
      <h1 className="text-2xl font-semibold">Plans and project credits</h1>
      <Plans />
      <PaymentsOverview />
      <Card title="Organisations">
        {orgs.isPending ? <p className="text-sm text-slate-600">Loading…</p> : null}
        {orgs.isError ? <Alert tone="error">{errorText(orgs.error)}</Alert> : null}
        {orgs.data ? (
          <div className="space-y-4">
            <SelectField
              label="Organisation"
              value={selected}
              onChange={setSelected}
              options={[
                { value: "", label: "Choose an organisation" },
                ...orgs.data.map((o) => ({
                  value: o.organization_id,
                  label: `${o.organization_name} (${o.registration_country}) · ${o.plan_name ?? "no plan"} · ${String(o.balance)} credits`,
                })),
              ]}
            />
            {selected ? <OrganisationBilling key={selected} orgId={selected} /> : null}
          </div>
        ) : null}
      </Card>
    </>
  );
}
