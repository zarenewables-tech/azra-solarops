import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { TEAM_ROLE_LABELS } from "../api/dashboards";
import { identityApi, isClientRole, type Role } from "../api/identity";
import { projectsApi, type Project, type TeamInput } from "../api/projects";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card, SelectField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

// Mirrors the server's checks (ADR 0018): the server refuses anyone else anyway.
const DESIGN_ROLES: readonly Role[] = [
  "org_owner",
  "org_admin",
  "project_manager",
  "design_engineer",
];
const CHECK_ROLES: readonly Role[] = ["qa_checker", "approving_engineer"];

export function ProjectTeamCard({
  project,
  onChanged,
}: {
  project: Project;
  onChanged: (p: Project) => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const manage = can("projects.status");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<TeamInput>({
    project_manager_id: project.project_manager?.id ?? null,
    design_engineer_id: project.design_engineer?.id ?? null,
    qa_checker_id: project.qa_checker?.id ?? null,
  });
  const members = useQuery({
    queryKey: ["members", orgId],
    queryFn: () => identityApi.members(orgId),
    enabled: editing && Boolean(orgId),
  });
  const save = useMutation({
    mutationFn: () => projectsApi.updateTeam(orgId, project.id, form),
    onSuccess: (p) => {
      setEditing(false);
      onChanged(p);
    },
  });
  const active = (members.data ?? []).filter((m) => m.status === "active" && !isClientRole(m.role));
  const options = (roles: readonly Role[] | null) => [
    { value: "", label: "Not assigned" },
    ...active
      .filter((m) => roles === null || roles.includes(m.role))
      .map((m) => ({ value: m.user_id, label: `${m.full_name} (${m.role_label})` })),
  ];
  const field = (key: keyof TeamInput, label: string, roles: readonly Role[] | null) => (
    <SelectField
      label={label}
      value={form[key] ?? ""}
      onChange={(v) => {
        setForm((f) => ({ ...f, [key]: v || null }));
      }}
      options={options(roles)}
    />
  );
  return (
    <Card
      title="Project team"
      actions={
        manage && !editing ? (
          <Button
            variant="secondary"
            onClick={() => {
              save.reset();
              setEditing(true);
            }}
          >
            Change team
          </Button>
        ) : null
      }
    >
      {editing ? (
        <form
          aria-label="Project team"
          className="space-y-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          {members.isPending ? <p className="text-sm text-slate-600">Loading team…</p> : null}
          {members.isError ? <Alert tone="error">{errorText(members.error)}</Alert> : null}
          {field("project_manager_id", TEAM_ROLE_LABELS.project_manager, null)}
          {field("design_engineer_id", TEAM_ROLE_LABELS.design_engineer, DESIGN_ROLES)}
          {field("qa_checker_id", TEAM_ROLE_LABELS.qa_checker, CHECK_ROLES)}
          <p className="text-xs text-slate-500">
            The checker must be a different person from the engineer. This plans the work; every QA
            round still requires an independent checker and an approving engineer.
          </p>
          {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
          <div className="flex gap-2">
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save team"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setEditing(false);
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <dl className="space-y-2 text-sm">
          {(
            [
              ["project_manager", project.project_manager],
              ["design_engineer", project.design_engineer],
              ["qa_checker", project.qa_checker],
            ] as const
          ).map(([role, person]) => (
            <div key={role} className="flex justify-between gap-2">
              <dt className="text-slate-500">{TEAM_ROLE_LABELS[role]}</dt>
              <dd className="font-medium">{person?.full_name ?? "Not assigned"}</dd>
            </div>
          ))}
        </dl>
      )}
    </Card>
  );
}
