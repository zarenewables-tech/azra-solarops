import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import {
  dashboardsApi,
  TEAM_ROLE_LABELS,
  type MemberWorkload,
  type Workload,
} from "../api/dashboards";
import { STATUS_LABELS } from "../api/labels";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { QaQueueTable } from "./dashboardParts";

function CapacityBadge({ m }: { m: MemberWorkload }) {
  if (m.over_capacity === null) return <span className="text-slate-500">Not set</span>;
  return (
    <span>
      {m.capacity_active_projects}{" "}
      {m.over_capacity ? <Badge tone="danger">Over capacity</Badge> : null}
    </span>
  );
}

function EditMember({
  orgId,
  member,
  onDone,
}: {
  orgId: string;
  member: MemberWorkload;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const [skills, setSkills] = useState(member.skills.join(", "));
  const [capacity, setCapacity] = useState(
    member.capacity_active_projects === null ? "" : String(member.capacity_active_projects),
  );
  const save = useMutation({
    mutationFn: () =>
      dashboardsApi.updateMember(orgId, member.membership_id, {
        skills: skills
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        capacity_active_projects: capacity.trim() === "" ? null : Number(capacity),
      }),
    onSuccess: (data: Workload) => {
      qc.setQueryData(["workload", orgId], data);
      onDone();
    },
  });
  return (
    <form
      aria-label={`Skills and capacity for ${member.full_name}`}
      className="grid gap-3 rounded-md border border-slate-300 bg-slate-50 p-3 sm:grid-cols-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextField
        label="Skills (comma separated)"
        value={skills}
        onChange={(e) => {
          setSkills(e.target.value);
        }}
      />
      <TextField
        label="Capacity (active projects, blank for not set)"
        inputMode="numeric"
        value={capacity}
        onChange={(e) => {
          setCapacity(e.target.value);
        }}
      />
      <div className="flex items-end gap-2">
        <Button type="submit" disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </Button>
        <Button variant="secondary" type="button" onClick={onDone}>
          Cancel
        </Button>
      </div>
      {save.isError ? (
        <div className="sm:col-span-3">
          <Alert tone="error">{errorText(save.error)}</Alert>
        </div>
      ) : null}
    </form>
  );
}

function Members({ orgId, data }: { orgId: string; data: Workload }) {
  const { can } = useAuth();
  const [editing, setEditing] = useState<string | null>(null);
  const manage = can("workload.manage");
  return (
    <Card title="Team workload">
      <p className="mb-3 text-sm text-slate-600">
        Counts are active projects (not delivered, closed or cancelled) where the person is the
        planned project manager, design engineer or QA checker. Capacity and skills are entered by
        your managers; nothing is assumed when they are blank.
      </p>
      {data.members.length === 0 ? (
        <p className="text-sm text-slate-600">No active team members.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <caption className="sr-only">Team workload</caption>
            <thead className="text-slate-500">
              <tr>
                {[
                  "Name",
                  "Role",
                  "Skills",
                  "Managing",
                  "Designing",
                  "Checking",
                  "Active projects",
                  "Capacity",
                  "Open findings",
                  "Overdue",
                ].map((h) => (
                  <th key={h} scope="col" className="py-2 pr-4 font-medium">
                    {h}
                  </th>
                ))}
                {manage ? (
                  <th scope="col" className="py-2 pr-4 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                ) : null}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.members.map((m) => (
                <tr key={m.membership_id} className="align-top">
                  <td className="py-2 pr-4 font-medium">{m.full_name}</td>
                  <td className="py-2 pr-4">{m.role_label}</td>
                  <td className="py-2 pr-4">{m.skills.length ? m.skills.join(", ") : "—"}</td>
                  <td className="py-2 pr-4">{m.managing}</td>
                  <td className="py-2 pr-4">{m.designing}</td>
                  <td className="py-2 pr-4">{m.checking}</td>
                  <td className="py-2 pr-4">{m.active_projects}</td>
                  <td className="py-2 pr-4">
                    <CapacityBadge m={m} />
                  </td>
                  <td className="py-2 pr-4">{m.open_findings}</td>
                  <td className="py-2 pr-4">
                    {m.overdue_projects ? <Badge tone="danger">{m.overdue_projects}</Badge> : "0"}
                  </td>
                  {manage ? (
                    <td className="py-2 pr-4">
                      <Button
                        variant="secondary"
                        aria-label={`Edit skills and capacity for ${m.full_name}`}
                        onClick={() => {
                          setEditing(m.membership_id);
                        }}
                      >
                        Edit
                      </Button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing ? (
        <div className="mt-4">
          {data.members
            .filter((m) => m.membership_id === editing)
            .map((m) => (
              <EditMember
                key={m.membership_id}
                orgId={orgId}
                member={m}
                onDone={() => {
                  setEditing(null);
                }}
              />
            ))}
        </div>
      ) : null}
    </Card>
  );
}

function Unassigned({ data }: { data: Workload }) {
  return (
    <Card title="Projects missing a team member">
      {data.unassigned.length === 0 ? (
        <p className="text-sm text-slate-600">Every active project has a full planned team.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.unassigned.map((p) => (
            <li key={p.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span>
                <Link to={`/projects/${p.id}`} className="underline">
                  {p.project_number}
                </Link>{" "}
                {p.name} <span className="text-slate-500">· {STATUS_LABELS[p.status]}</span>
              </span>
              <span className="text-slate-700">
                Missing: {p.missing.map((r) => TEAM_ROLE_LABELS[r]).join(", ")}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function WorkloadPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const q = useQuery({
    queryKey: ["workload", orgId],
    queryFn: () => dashboardsApi.workload(orgId),
    enabled: Boolean(orgId) && can("analytics.read"),
  });
  if (!can("analytics.read")) {
    return <Alert tone="info">Team workload is available to managers only.</Alert>;
  }
  return (
    <>
      <h1 className="text-2xl font-semibold">Team &amp; workload</h1>
      {q.isPending ? <p className="text-sm text-slate-600">Loading team workload…</p> : null}
      {q.isError ? <Alert tone="error">{errorText(q.error)}</Alert> : null}
      {q.data ? (
        <>
          <Members orgId={orgId} data={q.data} />
          <Unassigned data={q.data} />
          <Card title="QA queue">
            <QaQueueTable items={q.data.qa_queue} label="Design revisions waiting for QA" />
          </Card>
        </>
      ) : null}
    </>
  );
}
