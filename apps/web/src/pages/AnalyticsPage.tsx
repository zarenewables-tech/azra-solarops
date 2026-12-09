import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { dashboardsApi, days, monthLabel, type Analytics, type Duration } from "../api/dashboards";
import { SEVERITY_LABELS, type FindingSeverity } from "../api/reviews";
import { useAuth } from "../auth/authState";
import { Alert, Card, SelectField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const pct = (value: string | null) => (value === null ? "No data" : `${value} %`);

function DurationCard({ title, d, note }: { title: string; d: Duration; note: string }) {
  return (
    <Card title={title}>
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-slate-500">Projects counted</dt>
          <dd className="text-xl font-semibold">{d.count}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Median</dt>
          <dd className="text-xl font-semibold">{days(d.median_days)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Average</dt>
          <dd className="text-xl font-semibold">{days(d.mean_days)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Longest</dt>
          <dd className="text-xl font-semibold">{days(d.max_days)}</dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-slate-500">{note}</p>
    </Card>
  );
}

function Throughput({ a }: { a: Analytics }) {
  return (
    <Card title="Monthly throughput">
      <div className="overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <caption className="sr-only">Monthly throughput</caption>
          <thead className="text-slate-500">
            <tr>
              {[
                "Month",
                "Projects created",
                "Projects delivered",
                "Revisions issued",
                "QA rounds closed",
              ].map((h) => (
                <th key={h} scope="col" className="py-2 pr-4 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {a.months.map((m) => (
              <tr key={m.month_start}>
                <th scope="row" className="py-2 pr-4 font-medium">
                  {monthLabel(m.month_start)}
                </th>
                <td className="py-2 pr-4">{m.projects_created}</td>
                <td className="py-2 pr-4">{m.projects_delivered}</td>
                <td className="py-2 pr-4">{m.revisions_issued}</td>
                <td className="py-2 pr-4">{m.qa_rounds_closed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Quality({ a }: { a: Analytics }) {
  const severities = Object.keys(SEVERITY_LABELS) as FindingSeverity[];
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card title="Revisions">
        <dl className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <dt className="text-slate-500">Issued</dt>
            <dd className="text-xl font-semibold">{a.revisions.issued}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Re-issues (R1 and later)</dt>
            <dd className="text-xl font-semibold">{a.revisions.reissues}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Re-issue rate</dt>
            <dd className="text-xl font-semibold">{pct(a.revisions.reissue_percent)}</dd>
          </div>
        </dl>
      </Card>
      <Card title="Internal QA">
        <dl className="grid grid-cols-3 gap-3 text-sm">
          <div>
            <dt className="text-slate-500">Rounds approved</dt>
            <dd className="text-xl font-semibold">{a.qa.approved}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Rounds returned</dt>
            <dd className="text-xl font-semibold">{a.qa.returned}</dd>
          </div>
          <div>
            <dt className="text-slate-500">First-pass approval</dt>
            <dd className="text-xl font-semibold">{pct(a.qa.first_pass_percent)}</dd>
          </div>
        </dl>
        <h3 className="mt-4 text-sm font-semibold">Findings raised</h3>
        <ul className="mt-1 flex flex-wrap gap-4 text-sm">
          {severities.map((s) => (
            <li key={s}>
              {SEVERITY_LABELS[s]}: <strong>{a.qa.findings_by_severity[s]}</strong>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function AnalyticsPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [months, setMonths] = useState("6");
  const q = useQuery({
    queryKey: ["analytics", orgId, months],
    queryFn: () => dashboardsApi.analytics(orgId, Number(months)),
    enabled: Boolean(orgId) && can("analytics.read"),
  });
  if (!can("analytics.read")) {
    return <Alert tone="info">Reports and analytics are available to managers only.</Alert>;
  }
  const a = q.data;
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-2xl font-semibold">Reports &amp; analytics</h1>
        <SelectField
          label="Period"
          value={months}
          onChange={setMonths}
          options={[
            { value: "3", label: "Last 3 months" },
            { value: "6", label: "Last 6 months" },
            { value: "12", label: "Last 12 months" },
            { value: "24", label: "Last 24 months" },
          ]}
        />
      </div>
      <p className="text-sm text-slate-600">
        Operational figures from your organisation&apos;s own records. They describe how work moved
        through the platform; they are not engineering results and say nothing about whether a
        design is correct or compliant.
      </p>
      {q.isPending ? <p className="text-sm text-slate-600">Loading analytics…</p> : null}
      {q.isError ? <Alert tone="error">{errorText(q.error)}</Alert> : null}
      {a ? (
        <>
          <p className="text-sm text-slate-500">
            {new Date(`${a.period_start}T00:00:00`).toLocaleDateString("en-GB")} to{" "}
            {new Date(`${a.period_end}T00:00:00`).toLocaleDateString("en-GB")} ({a.timezone})
          </p>
          <Throughput a={a} />
          <div className="grid gap-6 lg:grid-cols-2">
            <DurationCard
              title="Turnaround: intake to delivery"
              d={a.intake_to_delivery}
              note={a.definitions.intake_to_delivery ?? ""}
            />
            <DurationCard
              title="Turnaround: engineering to first issue"
              d={a.engineering_to_first_issue}
              note={a.definitions.engineering_to_first_issue ?? ""}
            />
          </div>
          <Quality a={a} />
          {a.credits_used === null ? null : (
            <Card title="Usage">
              <p className="text-sm">
                Project credits used in the period: <strong>{a.credits_used}</strong>
              </p>
            </Card>
          )}
          <Alert tone="info">
            <p className="font-medium">Not measured yet</p>
            <ul className="mt-1 list-disc pl-5">
              {a.not_tracked.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </Alert>
        </>
      ) : null}
    </>
  );
}
