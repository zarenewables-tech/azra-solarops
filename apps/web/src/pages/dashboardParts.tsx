import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { dashboardsApi, TEAM_ROLE_LABELS, type Dashboard, type QueueItem } from "../api/dashboards";
import { STATUS_LABELS } from "../api/labels";
import { SEVERITY_LABELS } from "../api/reviews";
import { Alert, Badge, Card } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const dateText = (iso: string | null) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB") : "No due date";

function Due({ due, overdue }: { due: string | null; overdue: boolean }) {
  return overdue ? (
    <Badge tone="danger">Overdue · {dateText(due)}</Badge>
  ) : (
    <span className="text-slate-600">{dateText(due)}</span>
  );
}

export function QaQueueTable({ items, label }: { items: QueueItem[]; label: string }) {
  if (items.length === 0) {
    return <p className="text-sm text-slate-600">No design revisions are waiting for QA.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-left text-sm">
        <caption className="sr-only">{label}</caption>
        <thead className="text-slate-500">
          <tr>
            <th scope="col" className="py-2 pr-4 font-medium">
              Project
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Round
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Waiting for
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Waiting
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Planned checker
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((q) => (
            <tr key={q.review_id}>
              <td className="py-2 pr-4">
                <Link to={`/projects/${q.project_id}/design`} className="underline">
                  {q.project_number}
                </Link>{" "}
                <span className="text-slate-600">{q.project_name}</span>
              </td>
              <td className="py-2 pr-4">{q.review_number}</td>
              <td className="py-2 pr-4">
                {q.waiting_for === "check" ? "Independent check" : "Approving engineer"}{" "}
                {q.you_can_act ? <Badge tone="warning">You can act</Badge> : null}
              </td>
              <td className="py-2 pr-4">{q.waiting_days} days</td>
              <td className="py-2 pr-4">{q.assigned_checker ?? "Not planned"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MyWork({ data }: { data: Dashboard }) {
  return (
    <Card title="My work">
      {data.my_projects.length === 0 && data.my_findings.length === 0 ? (
        <p className="text-sm text-slate-600">
          No active projects or open QA findings are assigned to you.
        </p>
      ) : null}
      {data.my_projects.length > 0 ? (
        <ul className="divide-y divide-slate-100 text-sm" aria-label="My projects">
          {data.my_projects.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <Link to={`/projects/${p.id}`} className="font-medium underline">
                  {p.project_number}
                </Link>{" "}
                {p.name}{" "}
                <span className="text-slate-500">
                  · {p.roles.map((r) => TEAM_ROLE_LABELS[r]).join(", ")} · {STATUS_LABELS[p.status]}
                </span>
              </span>
              <Due due={p.due_date} overdue={p.overdue} />
            </li>
          ))}
        </ul>
      ) : null}
      {data.my_findings.length > 0 ? (
        <>
          <h3 className="mt-4 text-sm font-semibold">QA findings assigned to me</h3>
          <ul className="divide-y divide-slate-100 text-sm" aria-label="QA findings assigned to me">
            {data.my_findings.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <Link to={`/projects/${f.project_id}/design`} className="underline">
                    {f.project_number} · finding {f.finding_number}
                  </Link>{" "}
                  <Badge tone={f.severity === "critical" ? "danger" : "warning"}>
                    {SEVERITY_LABELS[f.severity]}
                  </Badge>{" "}
                  {f.status === "resolved" ? (
                    <span className="text-slate-500">Fixed, waiting for the checker · </span>
                  ) : null}
                  <span className="text-slate-700">{f.description}</span>
                </span>
                <Due due={f.due_date} overdue={f.overdue} />
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Card>
  );
}

function Stages({ data }: { data: Dashboard }) {
  return (
    <Card title="Active projects by stage">
      {data.stage_counts.length === 0 ? (
        <p className="text-sm text-slate-600">No active projects yet.</p>
      ) : (
        <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
          {data.stage_counts.map((s) => (
            <div key={s.status} className="rounded-md border border-slate-200 p-3">
              <dt className="text-slate-500">{STATUS_LABELS[s.status]}</dt>
              <dd className="text-xl font-semibold">{s.count}</dd>
            </div>
          ))}
        </dl>
      )}
    </Card>
  );
}

function Overdue({ data }: { data: Dashboard }) {
  return (
    <Card title={`Overdue projects (${String(data.overdue_total)})`}>
      {data.overdue_total === 0 ? (
        <p className="text-sm text-slate-600">No active project is past its due date.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.overdue_projects.map((p) => (
            <li key={p.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span>
                <Link to={`/projects/${p.id}`} className="underline">
                  {p.project_number}
                </Link>{" "}
                {p.name} <span className="text-slate-500">· {STATUS_LABELS[p.status]}</span>
              </span>
              <Due due={p.due_date} overdue />
            </li>
          ))}
        </ul>
      )}
      {data.overdue_total > data.overdue_projects.length ? (
        <p className="mt-2 text-xs text-slate-500">
          Showing the first {data.overdue_projects.length}. Filter the project list for the rest.
        </p>
      ) : null}
    </Card>
  );
}

function Activity({ data }: { data: Dashboard }) {
  return (
    <Card title="Recent activity">
      {data.recent_activity.length === 0 ? (
        <p className="text-sm text-slate-600">Nothing has happened on any project yet.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {data.recent_activity.map((a, i) => (
            <li key={`${a.created_at}-${String(i)}`}>
              <Link to={`/projects/${a.project_id}`} className="underline">
                {a.project_number}
              </Link>{" "}
              {a.summary}
              <span className="block text-xs text-slate-500">
                {a.actor ?? "System"} · {new Date(a.created_at).toLocaleString("en-GB")}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Usage({ data }: { data: Dashboard }) {
  const u = data.usage;
  return (
    <Card title="This month">
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-slate-500">Projects created</dt>
          <dd className="text-xl font-semibold">{u.projects_created}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Document packages generated</dt>
          <dd className="text-xl font-semibold">{u.packages_generated}</dd>
        </div>
        {u.credits_used === null ? null : (
          <div>
            <dt className="text-slate-500">Project credits used</dt>
            <dd className="text-xl font-semibold">{u.credits_used}</dd>
          </div>
        )}
      </dl>
    </Card>
  );
}

export function DashboardOverview({ orgId }: { orgId: string }) {
  const q = useQuery({
    queryKey: ["dashboard", orgId],
    queryFn: () => dashboardsApi.dashboard(orgId),
  });
  if (q.isPending) return <p className="text-sm text-slate-600">Loading your dashboard…</p>;
  if (q.isError) return <Alert tone="error">{errorText(q.error)}</Alert>;
  const data = q.data;
  return (
    <>
      <MyWork data={data} />
      <Card title="QA queue">
        <QaQueueTable items={data.qa_queue} label="Design revisions waiting for QA" />
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Stages data={data} />
        <Overdue data={data} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Activity data={data} />
        <Usage data={data} />
      </div>
    </>
  );
}
