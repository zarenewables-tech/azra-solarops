import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { projectsApi, type Project } from "../api/projects";
import { rulesApi } from "../api/rules";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, CheckboxField, SelectField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

/** The one published rule pack this project uses (blueprint 3; CLAUDE.md rule 17). */
export function RulePackCard({
  project,
  onChanged,
}: {
  project: Project;
  onChanged: (p: Project) => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const canSelect = can("rule_pack.select");
  const [choice, setChoice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const packs = useQuery({
    queryKey: ["rules", "packs", project.country_code],
    queryFn: () => rulesApi.packs(project.country_code),
    enabled: canSelect,
  });
  const save = useMutation({
    mutationFn: (id: string | null) => projectsApi.selectRulePack(orgId, project.id, id),
    onSuccess: (p) => {
      setChoice("");
      setConfirmed(false);
      onChanged(p);
    },
  });
  const current = project.rule_pack;
  const options = (packs.data ?? []).filter(
    (p) => p.status === "published" && p.id !== current?.id,
  );
  return (
    <Card title="Rule pack">
      {current ? (
        <div className="space-y-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/rules/packs/${current.id}`} className="font-medium underline">
              {current.label}
            </Link>
            <Badge tone={current.usable ? "success" : "danger"}>
              {current.usable ? "In use" : "Cannot be used"}
            </Badge>
          </div>
          <p className="text-slate-600">
            Effective {current.effective_from ?? "—"}
            {current.effective_to ? ` to ${current.effective_to}` : ""}. Checked against{" "}
            {current.reference_date}.
          </p>
          {current.selected_by ? (
            <p className="text-xs text-slate-500">
              Confirmed applicable by {current.selected_by.full_name}
              {current.selected_at
                ? ` on ${new Date(current.selected_at).toLocaleDateString()}`
                : ""}
            </p>
          ) : null}
          {current.problem ? <Alert tone="error">{current.problem}</Alert> : null}
        </div>
      ) : (
        <Alert tone="warning">
          No rule pack selected. Checks that need country or jurisdiction values (for example MPPT
          current design factors) stay NOT CHECKED.
        </Alert>
      )}
      {canSelect ? (
        <form
          className="mt-4 space-y-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate(choice);
          }}
        >
          {packs.isError ? <Alert tone="error">{errorText(packs.error)}</Alert> : null}
          {packs.isSuccess && options.length === 0 ? (
            <p className="text-sm text-slate-600">
              No {current ? "other " : ""}published {project.country_code === "IN" ? "India" : "US"}{" "}
              rule packs are available.
            </p>
          ) : null}
          {options.length ? (
            <>
              <SelectField
                label={current ? "Change to" : "Choose a published pack"}
                value={choice}
                onChange={setChoice}
                options={[
                  { value: "", label: "Choose a pack" },
                  ...options.map((p) => ({
                    value: p.id,
                    label: `${p.label} (from ${p.effective_from ?? "—"})`,
                  })),
                ]}
              />
              <CheckboxField
                label={project.rule_pack_statement}
                checked={confirmed}
                onChange={setConfirmed}
              />
              <Button type="submit" busy={save.isPending} disabled={!choice || !confirmed}>
                Use this rule pack
              </Button>
            </>
          ) : null}
          {current ? (
            <Button
              variant="secondary"
              busy={save.isPending}
              onClick={() => {
                save.mutate(null);
              }}
            >
              Stop using {current.label}
            </Button>
          ) : null}
          {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
        </form>
      ) : null}
    </Card>
  );
}
