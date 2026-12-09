import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";

import {
  DELIVERABLE_LABELS,
  FORMAT_LABELS,
  GRID_LABELS,
  PHASE_LABELS,
  PRIORITY_LABELS,
  REVIEW_LABELS,
  STATUS_LABELS,
  TYPE_LABELS,
} from "../api/labels";
import { projectsApi, type Project, type ProjectStatus } from "../api/projects";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { IntakeChecklist, JurisdictionBanner, ProjectFiles, StatusBadge } from "./projectParts";
import { ClientReviewCard } from "./ClientReviewCard";
import { PackageCompare } from "./PackageCompare";
import { ProjectTeamCard } from "./ProjectTeamCard";
import { QuotesCard } from "./QuotesCard";
import { RulePackCard } from "./RulePackCard";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-slate-500">{label}</dt>
      <dd className="whitespace-pre-line">{children ?? "—"}</dd>
    </div>
  );
}

const show = (value: string | null | undefined, unit = "") =>
  value === null || value === undefined || value === "" ? "—" : `${value}${unit}`;

function StatusControl({
  project,
  onChanged,
}: {
  project: Project;
  onChanged: (p: Project) => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [next, setNext] = useState<ProjectStatus | "">("");
  const [note, setNote] = useState("");
  const change = useMutation({
    mutationFn: () =>
      projectsApi.changeStatus(orgId, project.id, next as ProjectStatus, note || undefined),
    onSuccess: (p) => {
      setNext("");
      setNote("");
      onChanged(p);
    },
  });
  const choices = (Object.keys(STATUS_LABELS) as ProjectStatus[])
    .filter((s) => s !== project.status)
    .map((s) => ({ value: s, label: STATUS_LABELS[s] }));
  return (
    <form
      className="grid items-end gap-3 sm:grid-cols-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        change.mutate();
      }}
    >
      <SelectField
        label="Change status to"
        value={next}
        onChange={(v) => {
          setNext(v as ProjectStatus | "");
        }}
        options={[{ value: "", label: "Choose a status" }, ...choices]}
      />
      <TextField
        label="Note (optional)"
        value={note}
        maxLength={300}
        onChange={(e) => {
          setNote(e.target.value);
        }}
      />
      <Button type="submit" busy={change.isPending} disabled={!next}>
        Update status
      </Button>
      <p className="text-xs text-slate-500 sm:col-span-3">
        “Approved for issue” needs the latest design revision approved by an approving engineer, and
        “Delivered” needs it issued. Engineering statuses need a complete intake. Starting
        engineering uses project credits when your organisation has a plan.
      </p>
      {change.isError ? (
        <div className="sm:col-span-3">
          <Alert tone="error">{errorText(change.error)}</Alert>
        </div>
      ) : null}
    </form>
  );
}

function Activity({ orgId, projectId }: { orgId: string; projectId: string }) {
  const activity = useQuery({
    queryKey: ["activity", orgId, projectId],
    queryFn: () => projectsApi.activity(orgId, projectId),
  });
  if (activity.isPending) return <p className="text-sm text-slate-600">Loading activity…</p>;
  if (activity.isError) return <Alert tone="error">{errorText(activity.error)}</Alert>;
  if (activity.data.length === 0) return <p className="text-sm text-slate-600">No activity yet.</p>;
  return (
    <ol className="space-y-3 text-sm">
      {activity.data.map((e) => (
        <li key={e.id} className="border-l-2 border-slate-200 pl-3">
          <p>{e.summary}</p>
          <p className="text-xs text-slate-500">
            {e.actor?.full_name ?? "System"} · {new Date(e.created_at).toLocaleString()}
            {typeof e.details.note === "string" ? ` · “${e.details.note}”` : ""}
          </p>
        </li>
      ))}
    </ol>
  );
}

export function ProjectDetailPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const { projectId = "" } = useParams();
  const qc = useQueryClient();
  const project = useQuery({
    queryKey: ["project", orgId, projectId],
    queryFn: () => projectsApi.get(orgId, projectId),
    enabled: Boolean(orgId && projectId),
  });
  const setProject = (p: Project) => {
    qc.setQueryData(["project", orgId, projectId], p);
    void qc.invalidateQueries({ queryKey: ["projects", orgId] });
    void qc.invalidateQueries({ queryKey: ["activity", orgId, projectId] });
  };
  const validate = useMutation({
    mutationFn: () => projectsApi.validateIntake(orgId, projectId),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["project", orgId, projectId] });
      await qc.invalidateQueries({ queryKey: ["activity", orgId, projectId] });
    },
  });

  if (project.isPending) return <p className="text-slate-600">Loading project…</p>;
  if (project.isError) return <Alert tone="error">{errorText(project.error)}</Alert>;
  const p = project.data;
  const india = p.country_code === "IN";
  const auth = india ? p.authority.india : p.authority.us;

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">
            <Link to="/projects" className="underline">
              Projects
            </Link>{" "}
            / {p.project_number}
          </p>
          <h1 className="text-2xl font-semibold">{p.name}</h1>
          <div className="mt-2 flex flex-wrap gap-2">
            <StatusBadge status={p.status} />
            <Badge>{india ? "India pack" : "US pack"}</Badge>
            <Badge>{TYPE_LABELS[p.project_type]}</Badge>
            {p.pm_surya_ghar_scheme ? <Badge>PM Surya Ghar scheme</Badge> : null}
            <Badge>{PRIORITY_LABELS[p.priority]} priority</Badge>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {can("design.read") ? (
            <Link
              to={`/projects/${p.id}/design`}
              className="inline-flex items-center rounded-md bg-white px-3 py-2 text-sm font-medium text-slate-900 ring-1 ring-inset ring-slate-300 hover:bg-slate-50"
            >
              Design revisions
            </Link>
          ) : null}
          {can("projects.update") ? (
            <Link
              to={`/projects/${p.id}/edit?step=${String(p.wizard_step)}`}
              className="inline-flex items-center rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-700"
            >
              {p.intake.ready_for_engineering
                ? "Edit project"
                : `Continue intake (step ${String(p.wizard_step)})`}
            </Link>
          ) : null}
        </div>
      </div>

      <JurisdictionBanner project={p} onChanged={setProject} />

      {can("projects.status") ? (
        <Card title="Status">
          <StatusControl project={p} onChanged={setProject} />
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card title="Overview">
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <Field label="Client">{p.client?.company_name ?? "—"}</Field>
              <Field label="Project manager">{p.project_manager?.full_name ?? "—"}</Field>
              <Field label="Due date">{show(p.due_date)}</Field>
              <Field label="Currency / units">
                {p.currency} · {p.unit_system === "metric" ? "Metric" : "Imperial"}
              </Field>
              <Field label="Address">
                {[p.address, p.city_county, p.district, p.state_region, p.postal_code]
                  .filter(Boolean)
                  .join(", ") || "—"}
              </Field>
              <Field label="Coordinates">
                {p.latitude && p.longitude ? `${p.latitude}, ${p.longitude}` : "—"}
              </Field>
              <Field label={india ? "DISCOM" : "Utility"}>{show(p.utility_or_discom)}</Field>
              {india ? null : <Field label="AHJ">{show(p.ahj_name)}</Field>}
            </dl>
          </Card>
          <Card title="Electrical intake (as reported)">
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <Field label="Grid connection">{GRID_LABELS[p.grid_connection]}</Field>
              <Field label="Service voltage">{show(p.service_voltage_v, " V")}</Field>
              <Field label="Phase">{PHASE_LABELS[p.service_phase]}</Field>
              <Field label="Frequency">{show(p.frequency_hz, " Hz")}</Field>
              <Field label="Target DC capacity">{show(p.target_dc_capacity_kw, " kW")}</Field>
              <Field label="Target AC capacity">{show(p.target_ac_capacity_kw, " kW")}</Field>
            </dl>
            <p className="mt-3 text-xs text-slate-500">
              Intake values entered by the project team. They are not calculated or checked by the
              software.
            </p>
          </Card>
          <Card title={india ? "India authority details" : "US authority details"}>
            {auth ? (
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                {india && p.authority.india ? (
                  <>
                    <Field label="SERC">{show(p.authority.india.serc)}</Field>
                    <Field label="Consumer category">
                      {show(p.authority.india.consumer_category)}
                    </Field>
                    <Field label="Metering arrangement">
                      {show(p.authority.india.metering_arrangement?.replace(/_/g, " "))}
                    </Field>
                    <Field label="Electrical inspector / CEIG">
                      {show(p.authority.india.electrical_inspector_status?.replace(/_/g, " "))}
                    </Field>
                  </>
                ) : p.authority.us ? (
                  <>
                    <Field label="County">{show(p.authority.us.county)}</Field>
                    <Field label="Adopted NEC edition (entered)">
                      {show(p.authority.us.adopted_nec_edition)}
                    </Field>
                    <Field label="Edition source">{show(p.authority.us.adopted_code_source)}</Field>
                    <Field label="PE stamp">
                      {show(p.authority.us.pe_stamp_status?.replace(/_/g, " "))}
                    </Field>
                  </>
                ) : null}
              </dl>
            ) : null}
          </Card>
          <Card title="Deliverables">
            {p.deliverables.length === 0 ? (
              <p className="text-sm text-slate-600">No deliverables chosen yet.</p>
            ) : (
              <ul className="divide-y divide-slate-100 text-sm">
                {p.deliverables.map((d) => (
                  <li key={d.id} className="flex flex-wrap justify-between gap-2 py-2">
                    <span className="font-medium">{DELIVERABLE_LABELS[d.deliverable_type]}</span>
                    <span className="text-slate-600">
                      {FORMAT_LABELS[d.format]} · {REVIEW_LABELS[d.review_level]} · due{" "}
                      {show(d.due_date)} · {d.status.replace(/_/g, " ")}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <QuotesCard projectId={p.id} />
          <ClientReviewCard projectId={p.id} />
          {can("documents.read") ? <PackageCompare orgId={orgId} projectId={p.id} /> : null}
          {can("files.read") ? (
            <Card title="Files">
              <ProjectFiles
                project={p}
                onUploaded={() => {
                  void qc.invalidateQueries({ queryKey: ["project", orgId, projectId] });
                }}
              />
            </Card>
          ) : null}
        </div>
        <div className="space-y-6">
          <ProjectTeamCard key={p.updated_at} project={p} onChanged={setProject} />
          <Card
            title="Intake checklist"
            actions={
              <Button
                variant="secondary"
                busy={validate.isPending}
                onClick={() => {
                  validate.mutate();
                }}
              >
                Re-check
              </Button>
            }
          >
            {validate.isError ? <Alert tone="error">{errorText(validate.error)}</Alert> : null}
            <IntakeChecklist report={p.intake} />
          </Card>
          <RulePackCard project={p} onChanged={setProject} />
          <Card title="Activity">
            <Activity orgId={orgId} projectId={p.id} />
          </Card>
        </div>
      </div>
    </>
  );
}
