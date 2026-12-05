import { useQuery } from "@tanstack/react-query";

import { billingApi } from "../api/billing";
import { useAuth } from "../auth/authState";
import { Alert, Card } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { BillingSummary, LedgerHistory, Reconciliation } from "./billingParts";
import { OrgInvoices } from "./invoiceParts";

/** APP-27 Billing & usage: plan, project credits and every credit movement. */
export function BillingPage() {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const billing = useQuery({
    queryKey: ["billing", orgId],
    queryFn: () => billingApi.billing(orgId),
    enabled: Boolean(orgId),
  });
  if (billing.isPending) return <p className="text-slate-600">Loading billing…</p>;
  if (billing.isError) return <Alert tone="error">{errorText(billing.error)}</Alert>;
  const b = billing.data;
  return (
    <>
      <h1 className="text-2xl font-semibold">Billing and project credits</h1>
      <BillingSummary billing={b} />
      <OrgInvoices orgId={orgId} />
      <Card title="Credit history">
        <div className="space-y-3">
          <Reconciliation billing={b} />
          <LedgerHistory billing={b} loadOlder={(before) => billingApi.ledger(orgId, before)} />
          <p className="text-xs text-slate-500">
            Entries can't be changed or deleted. Corrections and refunds appear as new entries. To
            buy credits or change your plan, contact Azra.
          </p>
        </div>
      </Card>
    </>
  );
}
