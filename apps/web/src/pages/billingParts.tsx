import { useState } from "react";

import {
  CREDIT_EVENT_LABELS,
  formatPrice,
  type Billing,
  type LedgerEntry,
  type LedgerPage,
} from "../api/billing";
import { Alert, Badge, Button } from "../components/ui";
import { errorText } from "../components/ui/errorText";

/** Plan, balance and the credit ledger, shared by the owner's page and Azra's admin page. */
export function BillingSummary({ billing }: { billing: Billing }) {
  const sub = billing.subscription;
  return (
    <div className="grid gap-4 md:grid-cols-3">
      <div className="rounded-md border border-slate-200 bg-white p-4">
        <p className="text-sm text-slate-500">Project credits available</p>
        <p className="text-3xl font-semibold" aria-label="Credit balance">
          {billing.balance}
        </p>
      </div>
      <div className="rounded-md border border-slate-200 bg-white p-4 md:col-span-2">
        <p className="text-sm text-slate-500">Plan</p>
        {sub ? (
          <>
            <p className="font-semibold">
              {sub.plan.name}{" "}
              <Badge tone={sub.status === "active" ? "success" : "warning"}>
                {sub.status.replace("_", " ")}
              </Badge>
            </p>
            <p className="text-sm text-slate-600">
              {formatPrice(sub.plan)}
              {sub.plan.price_includes_tax ? ", tax included" : ", plus applicable tax"} ·{" "}
              {sub.plan.included_seats} seats · {sub.plan.included_credits} credits included each
              period
            </p>
            <p className="text-sm text-slate-600">
              Current period {sub.period_start} to {sub.period_end}. Billed by Azra outside the
              software ({sub.provider}).
            </p>
          </>
        ) : (
          <p className="text-sm">No plan is set up.</p>
        )}
        <p className="mt-2 text-sm">{billing.charging}</p>
      </div>
    </div>
  );
}

export function Reconciliation({ billing }: { billing: Billing }) {
  const r = billing.reconciliation;
  return r.ok ? (
    <p className="text-sm text-emerald-800">
      Ledger checked: {r.entries} entries add up to the balance of {r.balance}, and no charge was
      recorded twice.
    </p>
  ) : (
    <Alert tone="error">
      <p className="font-semibold">The credit ledger does not add up. Contact Azra.</p>
      <ul className="ml-4 list-disc">
        {r.problems.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
    </Alert>
  );
}

export function LedgerTable({
  entries,
  onRefund,
}: {
  entries: LedgerEntry[];
  onRefund?: (entry: LedgerEntry) => void;
}) {
  if (entries.length === 0) {
    return <p className="text-sm text-slate-600">No credit activity yet.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Project credit ledger</caption>
        <thead className="text-slate-500">
          <tr>
            <th scope="col" className="py-2 pr-4 font-medium">
              No.
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              When
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              What
            </th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">
              Credits
            </th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">
              Balance
            </th>
            {onRefund ? (
              <th scope="col" className="py-2 font-medium">
                <span className="sr-only">Actions</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {entries.map((e) => (
            <tr key={e.id}>
              <td className="py-2 pr-4">{e.entry_number}</td>
              <td className="py-2 pr-4 whitespace-nowrap">
                {new Date(e.created_at).toLocaleString()}
              </td>
              <td className="py-2 pr-4">
                <span className="font-medium">{CREDIT_EVENT_LABELS[e.event_type]}</span>
                <span className="block text-slate-600">{e.description}</span>
                {e.provider_reference ? (
                  <span className="block text-xs text-slate-500">
                    Reference {e.provider_reference}
                  </span>
                ) : null}
                {e.created_by ? (
                  <span className="block text-xs text-slate-500">By {e.created_by.full_name}</span>
                ) : null}
                {e.refunded ? <Badge tone="neutral">Refunded</Badge> : null}
              </td>
              <td
                className={`py-2 pr-4 text-right font-mono ${e.credit_delta < 0 ? "text-red-800" : "text-emerald-800"}`}
              >
                {e.credit_delta > 0 ? `+${String(e.credit_delta)}` : e.credit_delta}
              </td>
              <td className="py-2 pr-4 text-right font-mono">{e.balance_after}</td>
              {onRefund ? (
                <td className="py-2">
                  {(e.event_type === "project_charge" || e.event_type === "revision_charge") &&
                  !e.refunded ? (
                    <Button
                      variant="secondary"
                      aria-label={`Refund entry ${String(e.entry_number)}`}
                      onClick={() => {
                        onRefund(e);
                      }}
                    >
                      Refund
                    </Button>
                  ) : null}
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The newest ledger page, with older pages loaded on request so every entry can be seen. */
export function LedgerHistory({
  billing,
  loadOlder,
  onRefund,
}: {
  billing: Billing;
  loadOlder: (before: number) => Promise<LedgerPage>;
  onRefund?: (entry: LedgerEntry) => void;
}) {
  const [older, setOlder] = useState<{ first: string; entries: LedgerEntry[]; more: boolean }>({
    first: "",
    entries: [],
    more: true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // Older pages belong to the newest page they were loaded under; a refreshed page resets them.
  const firstId = billing.entries[0]?.id ?? "";
  const extra = older.first === firstId ? older : { first: firstId, entries: [], more: true };
  const entries = [...billing.entries, ...extra.entries];
  const hasMore = billing.has_more_entries && extra.more;
  const last = entries[entries.length - 1];
  const more = async () => {
    if (!last) return;
    setBusy(true);
    setError(null);
    try {
      const page = await loadOlder(last.entry_number);
      setOlder({
        first: firstId,
        entries: [...extra.entries, ...page.entries],
        more: page.has_more,
      });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2">
      {onRefund ? (
        <LedgerTable entries={entries} onRefund={onRefund} />
      ) : (
        <LedgerTable entries={entries} />
      )}
      {error ? <Alert tone="error">{errorText(error)}</Alert> : null}
      {hasMore ? (
        <Button variant="secondary" busy={busy} onClick={() => void more()}>
          Show older entries
        </Button>
      ) : null}
    </div>
  );
}
