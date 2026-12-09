import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { monitoringApi, type ErrorGroup, type JobRow, type Monitoring } from "../api/monitoring";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-GB") : "—");

function Overview({ m }: { m: Monitoring }) {
  const q = m.queue;
  return (
    <Card title="Services">
      <dl className="grid gap-3 text-sm sm:grid-cols-4">
        {m.checks.map((c) => (
          <div key={c.name}>
            <dt className="text-slate-500">{c.name}</dt>
            <dd>
              {c.status === "ok" ? (
                <Badge tone="success">Answering · {c.latency_ms} ms</Badge>
              ) : (
                <Badge tone="danger">Not answering{c.detail ? ` (${c.detail})` : ""}</Badge>
              )}
            </dd>
          </div>
        ))}
        <div>
          <dt className="text-slate-500">Background jobs</dt>
          <dd>
            {q.backend === "inline" ? (
              "Run by the API itself (single-process mode)"
            ) : !q.reachable ? (
              <Badge tone="danger">Queue unreachable</Badge>
            ) : (
              <>
                {q.workers === 0 ? (
                  <Badge tone="danger">No worker running</Badge>
                ) : (
                  <Badge tone="success">{q.workers} worker(s)</Badge>
                )}{" "}
                <span className="text-slate-600">
                  {q.queued} waiting · {q.failed} failed in queue
                </span>
              </>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Jobs in the last 24 hours</dt>
          <dd>
            {m.jobs_last_24h.succeeded} done · {m.jobs_last_24h.failed} failed ·{" "}
            {m.jobs_last_24h.queued + m.jobs_last_24h.running} in progress
          </dd>
        </div>
      </dl>
    </Card>
  );
}

function Jobs({ title, rows, empty }: { title: string; rows: JobRow[]; empty: string }) {
  return (
    <Card title={title}>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-600">{empty}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <caption className="sr-only">{title}</caption>
            <thead className="text-slate-500">
              <tr>
                {["Organisation", "Job", "Status", "Attempts", "Error", "Created", "Finished"].map(
                  (h) => (
                    <th key={h} scope="col" className="py-2 pr-4 font-medium">
                      {h}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((j) => (
                <tr key={j.id}>
                  <td className="py-2 pr-4">{j.organization_name}</td>
                  <td className="py-2 pr-4">{j.job_type}</td>
                  <td className="py-2 pr-4">{j.status}</td>
                  <td className="py-2 pr-4">
                    {j.attempts} of {j.max_attempts}
                  </td>
                  <td className="py-2 pr-4">
                    {j.error_code ? `${j.error_code}: ${j.error_message ?? ""}` : "—"}
                  </td>
                  <td className="py-2 pr-4">{when(j.created_at)}</td>
                  <td className="py-2 pr-4">{when(j.finished_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function ResolveForm({ group }: { group: ErrorGroup }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const resolve = useMutation({
    mutationFn: () => monitoringApi.resolve(group.id, note),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["monitoring"] }),
  });
  return (
    <form
      aria-label={`Resolve error on ${group.route}`}
      className="mt-2 flex flex-wrap items-end gap-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        resolve.mutate();
      }}
    >
      <TextField
        label="What was done"
        value={note}
        maxLength={500}
        onChange={(e) => {
          setNote(e.target.value);
        }}
      />
      <Button type="submit" variant="secondary" disabled={resolve.isPending}>
        Mark resolved
      </Button>
      {resolve.isError ? <Alert tone="error">{errorText(resolve.error)}</Alert> : null}
    </form>
  );
}

function Errors({ m }: { m: Monitoring }) {
  return (
    <Card title={`Unexpected errors (${String(m.open_errors.length)} open)`}>
      <p className="mb-3 text-sm text-slate-600">
        Errors are grouped by where they happen. Only the error type, the code location and the
        route are kept; messages and request data are never stored. Use the request id to find the
        full entry in the server logs. An error that happens again after being resolved is reopened.
      </p>
      {m.open_errors.length === 0 ? (
        <p className="text-sm text-slate-600">No open errors.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {m.open_errors.map((g) => (
            <li key={g.id} className="py-3">
              <p className="font-medium">
                {g.exception_type} on {g.route}
              </p>
              <p className="text-slate-600">
                {g.source === "job" ? "Background job" : "API"} · {g.location} · {g.occurrences}{" "}
                time(s) · last {when(g.last_seen_at)} · request {g.last_request_id ?? "—"}
              </p>
              <ResolveForm group={g} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Alerts({ m }: { m: Monitoring }) {
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: () => monitoringApi.runChecks(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["monitoring"] }),
  });
  return (
    <Card
      title="Alerts"
      actions={
        <Button
          variant="secondary"
          disabled={run.isPending}
          onClick={() => {
            run.mutate();
          }}
        >
          {run.isPending ? "Checking…" : "Run checks now"}
        </Button>
      }
    >
      <p className="mb-3 text-sm text-slate-600">
        The monitor checks every 5 minutes and emails {m.alert_recipients} recipient(s) once per
        problem. Ongoing problems are repeated every {m.thresholds.alert_repeat_minutes} minutes.
        Jobs waiting over {m.thresholds.job_queued_alert_minutes} minutes or running over{" "}
        {m.thresholds.job_running_alert_minutes} minutes count as stuck.
      </p>
      {m.alert_recipients === 0 ? (
        <Alert tone="warning">
          No alert recipient is set. Set ALERT_EMAILS or make someone a platform admin.
        </Alert>
      ) : null}
      {run.isSuccess && run.data.delivery_failed ? (
        <Alert tone="warning">
          The alert email could not be sent. It will be tried again on the next check.
        </Alert>
      ) : null}
      {run.isSuccess && !run.data.delivery_failed ? (
        <Alert tone="success">
          Checked: {run.data.problems.length} problem(s), {run.data.sent.length} alert(s) sent.
        </Alert>
      ) : null}
      {run.isError ? <Alert tone="error">{errorText(run.error)}</Alert> : null}
      {m.alerts.length === 0 ? (
        <p className="mt-2 text-sm text-slate-600">No alerts have been sent.</p>
      ) : (
        <ul className="mt-2 divide-y divide-slate-100 text-sm">
          {m.alerts.map((a) => (
            <li key={a.alert_key} className="py-2">
              {a.summary}{" "}
              {a.cleared_at ? (
                <Badge tone="success">Cleared {when(a.cleared_at)}</Badge>
              ) : (
                <Badge tone="warning">Open</Badge>
              )}
              <span className="block text-xs text-slate-500">
                Sent {a.send_count} time(s), last {when(a.last_sent_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function SystemHealthPage() {
  const { me } = useAuth();
  const isAdmin = me?.user.is_platform_admin ?? false;
  const q = useQuery({
    queryKey: ["monitoring"],
    queryFn: () => monitoringApi.overview(),
    enabled: isAdmin,
    refetchInterval: 60_000,
  });
  if (!isAdmin) {
    return <Alert tone="info">System health is available to Azra platform admins only.</Alert>;
  }
  return (
    <>
      <h1 className="text-2xl font-semibold">System health (Azra)</h1>
      {q.isPending ? <p className="text-sm text-slate-600">Loading system health…</p> : null}
      {q.isError ? <Alert tone="error">{errorText(q.error)}</Alert> : null}
      {q.data ? (
        <>
          {q.data.healthy ? (
            <Alert tone="success">Everything is working. No open problems.</Alert>
          ) : (
            <Alert tone="warning">
              <p className="font-medium">{q.data.problems.length} problem(s) need attention</p>
              <ul className="mt-1 list-disc pl-5">
                {q.data.problems.map((p) => (
                  <li key={p.key}>{p.summary}</li>
                ))}
              </ul>
            </Alert>
          )}
          <Overview m={q.data} />
          <Jobs
            title="Stuck jobs"
            rows={q.data.stuck_jobs}
            empty="No job is waiting or running for too long."
          />
          <Jobs
            title="Failed jobs (last 7 days)"
            rows={q.data.failed_jobs}
            empty="No job failed in the last 7 days."
          />
          <Errors m={q.data} />
          <Alerts m={q.data} />
          <p className="text-xs text-slate-500">Updated {when(q.data.generated_at)}</p>
        </>
      ) : null}
    </>
  );
}
