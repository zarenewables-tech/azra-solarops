import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";

import {
  designApi,
  equipmentApi,
  type ChangeSource,
  type EquipmentType,
  type PvConfiguration,
  type Revision,
  type RevisionSummary,
} from "../api/equipment";
import {
  CHANGE_SOURCE_LABELS,
  CONFIG_FIELD_LABELS,
  EQUIPMENT_TYPE_LABELS,
  formatValue,
  REVISION_STATUS_LABELS,
  SOURCE_LABELS,
  specLabel,
} from "../api/equipmentLabels";
import { PHASE_LABELS } from "../api/labels";
import { projectsApi, type ServicePhase } from "../api/projects";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { CableRuns } from "./CableRuns";
import { CalculationPanel, StringLayout } from "./CalculationPanel";
import { DocumentPackages } from "./DocumentPackages";
import { IssuePanel } from "./IssuePanel";
import { ReviewPanel } from "./ReviewPanel";
import { VerificationBadge } from "./EquipmentPage";

const UNVERIFIED_LABEL = "Engineering worksheet — jurisdiction compliance not verified";

// ---- new revision -------------------------------------------------------------------------

function NewRevisionForm({
  orgId,
  projectId,
  first,
  onCreated,
}: {
  orgId: string;
  projectId: string;
  first: boolean;
  onCreated: (r: Revision) => void;
}) {
  const [reason, setReason] = useState(first ? "Initial design" : "");
  const [source, setSource] = useState<ChangeSource>(first ? "initial" : "engineer");
  const create = useMutation({
    mutationFn: () =>
      designApi.create(orgId, projectId, { revision_reason: reason, change_source: source }),
    onSuccess: onCreated,
  });
  const sources = (Object.keys(CHANGE_SOURCE_LABELS) as ChangeSource[]).filter((s) =>
    first ? s === "initial" : s !== "initial",
  );
  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      {first ? (
        <p className="text-sm text-slate-600">
          Start revision R0. System values entered during intake are copied in as a starting point.
          Design temperatures are never filled in for you.
        </p>
      ) : (
        <Alert tone="info">
          Starting a new revision locks the current draft permanently and copies its values and
          equipment forward. The locked revision can still be viewed and compared.
        </Alert>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label="Reason for this revision"
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
          }}
        />
        <SelectField
          label="What triggered it"
          value={source}
          onChange={(v) => {
            setSource(v as ChangeSource);
          }}
          options={sources.map((s) => ({ value: s, label: CHANGE_SOURCE_LABELS[s] }))}
        />
      </div>
      {create.isError ? <Alert tone="error">{errorText(create.error)}</Alert> : null}
      <Button type="submit" busy={create.isPending} disabled={!reason.trim()}>
        {first ? "Start R0" : "Create new revision"}
      </Button>
    </form>
  );
}

// ---- PV configuration ---------------------------------------------------------------------

type ConfigDraft = Record<keyof PvConfiguration, string>;

function toDraft(c: PvConfiguration): ConfigDraft {
  return {
    target_dc_capacity_kw: c.target_dc_capacity_kw ?? "",
    target_ac_capacity_kw: c.target_ac_capacity_kw ?? "",
    phase_type: c.phase_type,
    ac_voltage_v: c.ac_voltage_v ?? "",
    frequency_hz: c.frequency_hz ?? "",
    design_min_cell_temp_c: c.design_min_cell_temp_c ?? "",
    design_max_cell_temp_c: c.design_max_cell_temp_c ?? "",
    temperature_source: c.temperature_source ?? "",
    design_notes: c.design_notes ?? "",
  };
}

function ConfigurationSection({
  orgId,
  projectId,
  revision,
  canEdit,
  onSaved,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
  canEdit: boolean;
  onSaved: (r: Revision) => void;
}) {
  const editable = revision.editable && canEdit;
  const [draft, setDraft] = useState<ConfigDraft>(() => toDraft(revision.configuration));
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, string | null> = {};
      for (const [k, v] of Object.entries(draft)) body[k] = v.trim() ? v.trim() : null;
      body.phase_type = draft.phase_type;
      return designApi.saveConfiguration(orgId, projectId, revision.id, body);
    },
    onSuccess: onSaved,
  });
  const field = (key: keyof PvConfiguration, hint?: string) => (
    <TextField
      label={CONFIG_FIELD_LABELS[key] ?? key}
      hint={hint}
      inputMode="decimal"
      value={draft[key]}
      disabled={!editable}
      onChange={(e) => {
        setDraft({ ...draft, [key]: e.target.value });
      }}
    />
  );
  return (
    <Card title="System configuration">
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {field("target_dc_capacity_kw")}
          {field("target_ac_capacity_kw")}
          <SelectField
            label="Phase"
            value={draft.phase_type}
            disabled={!editable}
            onChange={(v) => {
              setDraft({ ...draft, phase_type: v });
            }}
            options={(Object.keys(PHASE_LABELS) as ServicePhase[]).map((p) => ({
              value: p,
              label: PHASE_LABELS[p],
            }))}
          />
          {field("ac_voltage_v")}
          {field("frequency_hz")}
        </div>
        <fieldset className="space-y-3">
          <legend className="text-sm font-semibold text-slate-800">Design temperatures</legend>
          <p className="text-xs text-slate-600">
            Enter the site design temperatures your engineer has chosen, and where they come from
            (for example a named weather dataset and station). The software does not supply these
            values.
          </p>
          <div className="grid gap-3 sm:grid-cols-3">
            {field("design_min_cell_temp_c")}
            {field("design_max_cell_temp_c")}
            <TextField
              label={CONFIG_FIELD_LABELS.temperature_source ?? "Temperature source"}
              value={draft.temperature_source}
              disabled={!editable}
              onChange={(e) => {
                setDraft({ ...draft, temperature_source: e.target.value });
              }}
            />
          </div>
        </fieldset>
        <TextAreaField
          label="Design notes"
          value={draft.design_notes}
          disabled={!editable}
          onChange={(e) => {
            setDraft({ ...draft, design_notes: e.target.value });
          }}
        />
        {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
        {save.isSuccess ? <Alert tone="success">Configuration saved.</Alert> : null}
        {editable ? (
          <Button
            busy={save.isPending}
            onClick={() => {
              save.mutate();
            }}
          >
            Save configuration
          </Button>
        ) : (
          <p className="text-xs text-slate-500">
            {revision.editable
              ? "You can view but not edit this revision."
              : "This revision is locked and cannot be changed."}
          </p>
        )}
      </div>
    </Card>
  );
}

// ---- equipment ----------------------------------------------------------------------------

function AddEquipment({
  orgId,
  projectId,
  revisionId,
  onAdded,
}: {
  orgId: string;
  projectId: string;
  revisionId: string;
  onAdded: (r: Revision) => void;
}) {
  const { can } = useAuth();
  const [mode, setMode] = useState<"catalogue" | "manual">("catalogue");
  const [modelId, setModelId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [tag, setTag] = useState("");
  const [manual, setManual] = useState({
    type: "module" as EquipmentType,
    manufacturer: "",
    model: "",
    source: "customer_supplied" as "customer_supplied" | "manual_entry",
  });
  const catalogue = useQuery({
    queryKey: ["equipment-models", orgId, "for-design"],
    queryFn: () => equipmentApi.models(orgId),
    enabled: can("equipment.read"),
  });
  const qty = quantity.trim() ? Number(quantity) : null;
  const add = useMutation({
    mutationFn: () =>
      mode === "catalogue"
        ? designApi.addFromCatalogue(orgId, projectId, revisionId, {
            equipment_model_id: modelId,
            quantity: qty,
            tag: tag || null,
          })
        : designApi.addManual(orgId, projectId, revisionId, {
            equipment_type: manual.type,
            manufacturer: manual.manufacturer,
            model: manual.model,
            source_type: manual.source,
            quantity: qty,
            tag: tag || null,
          }),
    onSuccess: (r) => {
      setModelId("");
      setQuantity("");
      setTag("");
      setManual({ ...manual, manufacturer: "", model: "" });
      onAdded(r);
    },
  });
  const ready =
    mode === "catalogue" ? Boolean(modelId) : manual.manufacturer.trim() && manual.model.trim();
  return (
    <form
      className="space-y-3 rounded-lg border border-slate-200 p-4"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <h3 className="text-sm font-semibold">Add equipment to this revision</h3>
      <SelectField
        label="From"
        value={mode}
        onChange={(v) => {
          setMode(v as "catalogue" | "manual");
        }}
        options={[
          { value: "catalogue", label: "Equipment library" },
          { value: "manual", label: "Customer-supplied or manual entry" },
        ]}
        className="sm:w-80"
      />
      {mode === "catalogue" ? (
        catalogue.isError ? (
          <Alert tone="error">{errorText(catalogue.error)}</Alert>
        ) : (
          <SelectField
            label="Equipment"
            value={modelId}
            onChange={setModelId}
            disabled={catalogue.isPending}
            options={[
              {
                value: "",
                label: catalogue.isPending
                  ? "Loading…"
                  : catalogue.data.length
                    ? "Choose equipment"
                    : "The library is empty — add equipment there first",
              },
              ...(catalogue.data ?? []).map((m) => ({
                value: m.id,
                label: `${EQUIPMENT_TYPE_LABELS[m.equipment_type]}: ${m.manufacturer.name} ${m.model_number}${m.datasheet_revision ? ` (rev ${m.datasheet_revision})` : ""}${m.verification_status === "verified" ? "" : " — unverified"}`,
              })),
            ]}
          />
        )
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            label="Equipment type"
            value={manual.type}
            onChange={(v) => {
              setManual({ ...manual, type: v as EquipmentType });
            }}
            options={(Object.keys(EQUIPMENT_TYPE_LABELS) as EquipmentType[]).map((t) => ({
              value: t,
              label: EQUIPMENT_TYPE_LABELS[t],
            }))}
          />
          <SelectField
            label="Source"
            value={manual.source}
            onChange={(v) => {
              setManual({ ...manual, source: v as "customer_supplied" | "manual_entry" });
            }}
            options={[
              { value: "customer_supplied", label: "Customer supplied" },
              { value: "manual_entry", label: "Manual entry" },
            ]}
          />
          <TextField
            label="Manufacturer"
            value={manual.manufacturer}
            onChange={(e) => {
              setManual({ ...manual, manufacturer: e.target.value });
            }}
          />
          <TextField
            label="Model"
            value={manual.model}
            onChange={(e) => {
              setManual({ ...manual, model: e.target.value });
            }}
          />
          <p className="text-xs text-slate-600 sm:col-span-2">
            Manual entries are always marked unverified and have no ratings until they are added to
            the equipment library from a datasheet.
          </p>
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label="Quantity (optional)"
          inputMode="numeric"
          value={quantity}
          onChange={(e) => {
            setQuantity(e.target.value);
          }}
        />
        <TextField
          label="Tag (optional)"
          hint="For example INV-1 or M1."
          value={tag}
          onChange={(e) => {
            setTag(e.target.value);
          }}
        />
      </div>
      {add.isError ? <Alert tone="error">{errorText(add.error)}</Alert> : null}
      <Button type="submit" busy={add.isPending} disabled={!ready}>
        Add equipment
      </Button>
    </form>
  );
}

function EquipmentSection({
  orgId,
  projectId,
  revision,
  canEdit,
  onChanged,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
  canEdit: boolean;
  onChanged: (r?: Revision) => void;
}) {
  const editable = revision.editable && canEdit;
  const remove = useMutation({
    mutationFn: (snapshotId: string) =>
      designApi.removeEquipment(orgId, projectId, revision.id, snapshotId),
    onSuccess: () => {
      onChanged();
    },
  });
  return (
    <Card title="Equipment in this revision">
      <div className="space-y-4">
        <p className="text-xs text-slate-600">
          Each item is a frozen copy of the equipment data at the time it was added. Later edits to
          the equipment library do not change this revision.
        </p>
        {revision.equipment.length === 0 ? (
          <p className="text-sm text-slate-600">No equipment added yet.</p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm">
            {revision.equipment.map((s) => (
              <li key={s.id} className="space-y-1 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <span className="font-medium">
                      {s.tag ? `${s.tag}: ` : ""}
                      {s.manufacturer} {s.model}
                    </span>
                    <span className="ml-2 text-slate-500">
                      {EQUIPMENT_TYPE_LABELS[s.equipment_type]}
                      {s.quantity ? ` × ${String(s.quantity)}` : ""}
                      {s.datasheet_revision ? ` · rev ${s.datasheet_revision}` : ""}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    <Badge>{SOURCE_LABELS[s.source_type]}</Badge>
                    <VerificationBadge status={s.verified_status} />
                    {editable ? (
                      <Button
                        variant="secondary"
                        busy={remove.isPending && remove.variables === s.id}
                        onClick={() => {
                          if (window.confirm(`Remove ${s.manufacturer} ${s.model}?`))
                            remove.mutate(s.id);
                        }}
                      >
                        Remove
                      </Button>
                    ) : null}
                  </span>
                </div>
                {s.missing_fields.length > 0 ? (
                  <p className="text-xs text-amber-900">
                    Missing ratings:{" "}
                    {s.missing_fields.map((k) => specLabel(s.equipment_type, k)).join(", ")}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
        {editable ? (
          <AddEquipment
            orgId={orgId}
            projectId={projectId}
            revisionId={revision.id}
            onAdded={onChanged}
          />
        ) : null}
      </div>
    </Card>
  );
}

// ---- compare ------------------------------------------------------------------------------

function CompareSection({
  orgId,
  projectId,
  revisions,
}: {
  orgId: string;
  projectId: string;
  revisions: RevisionSummary[];
}) {
  const ordered = [...revisions].sort((a, b) => a.revision_number - b.revision_number);
  const [base, setBase] = useState(ordered.at(-2)?.id ?? "");
  const [target, setTarget] = useState(ordered.at(-1)?.id ?? "");
  const comparison = useQuery({
    queryKey: ["design-compare", orgId, projectId, base, target],
    queryFn: () => designApi.compare(orgId, projectId, base, target),
    enabled: Boolean(base && target && base !== target),
  });
  const options = ordered.map((r) => ({ value: r.id, label: r.revision_code }));
  const c = comparison.data;
  return (
    <Card title="Compare revisions">
      <div className="space-y-4">
        <div className="flex flex-wrap gap-3">
          <SelectField label="From" value={base} onChange={setBase} options={options} />
          <SelectField label="To" value={target} onChange={setTarget} options={options} />
        </div>
        {base === target ? (
          <p className="text-sm text-slate-600">Choose two different revisions.</p>
        ) : comparison.isPending ? (
          <p className="text-sm text-slate-600">Comparing…</p>
        ) : comparison.isError ? (
          <Alert tone="error">{errorText(comparison.error)}</Alert>
        ) : c ? (
          c.configuration_changes.length === 0 && c.equipment_changes.length === 0 ? (
            <p className="text-sm text-slate-600">No differences.</p>
          ) : (
            <div className="space-y-3 text-sm">
              {c.configuration_changes.length > 0 ? (
                <table className="w-full">
                  <caption className="mb-1 text-left font-semibold">Configuration</caption>
                  <thead>
                    <tr className="text-left text-slate-500">
                      <th scope="col">Field</th>
                      <th scope="col">{c.base.revision_code}</th>
                      <th scope="col">{c.target.revision_code}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.configuration_changes.map((f) => (
                      <tr key={f.field} className="border-t border-slate-100">
                        <td className="py-1 pr-3">{CONFIG_FIELD_LABELS[f.field] ?? f.field}</td>
                        <td className="py-1 pr-3">{formatValue(f.before)}</td>
                        <td className="py-1">{formatValue(f.after)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : null}
              {c.equipment_changes.length > 0 ? (
                <div>
                  <h3 className="mb-1 font-semibold">Equipment</h3>
                  <ul className="space-y-2">
                    {c.equipment_changes.map((e, i) => (
                      <li key={i}>
                        <Badge
                          tone={
                            e.change === "added"
                              ? "success"
                              : e.change === "removed"
                                ? "danger"
                                : "warning"
                          }
                        >
                          {e.change}
                        </Badge>{" "}
                        {EQUIPMENT_TYPE_LABELS[e.equipment_type]}: {e.label}
                        {e.fields.length > 0 ? (
                          <ul className="ml-4 list-disc text-slate-700">
                            {e.fields.map((f) => (
                              <li key={f.field}>
                                {specLabel(e.equipment_type, f.field)}: {formatValue(f.before)} →{" "}
                                {formatValue(f.after)}
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          )
        ) : null}
      </div>
    </Card>
  );
}

// ---- page ---------------------------------------------------------------------------------

export function DesignPage() {
  const { projectId = "" } = useParams();
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const canEdit = can("design.edit");
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const project = useQuery({
    queryKey: ["project", orgId, projectId],
    queryFn: () => projectsApi.get(orgId, projectId),
    enabled: Boolean(orgId && projectId),
  });
  const revisions = useQuery({
    queryKey: ["design-revisions", orgId, projectId],
    queryFn: () => designApi.list(orgId, projectId),
    enabled: Boolean(orgId && projectId),
  });
  const currentId = selected ?? revisions.data?.[0]?.id ?? null;
  const revision = useQuery({
    queryKey: ["design-revision", orgId, projectId, currentId],
    queryFn: () => designApi.get(orgId, projectId, currentId ?? ""),
    enabled: Boolean(currentId),
  });

  const refresh = async (r?: Revision) => {
    // Creating a revision locks the previous one, so every cached revision may be stale.
    await qc.invalidateQueries({ queryKey: ["design-revision", orgId, projectId] });
    if (r) qc.setQueryData(["design-revision", orgId, projectId, r.id], r);
    await qc.invalidateQueries({ queryKey: ["design-revisions", orgId, projectId] });
    await qc.invalidateQueries({ queryKey: ["design-compare", orgId, projectId] });
    // Stored runs may now be out of date ("inputs changed since calculation").
    await qc.invalidateQueries({ queryKey: ["calculations", orgId, projectId] });
  };

  if (project.isPending || revisions.isPending) {
    return <p className="text-slate-600">Loading design…</p>;
  }
  if (project.isError) return <Alert tone="error">{errorText(project.error)}</Alert>;
  if (revisions.isError) return <Alert tone="error">{errorText(revisions.error)}</Alert>;
  const p = project.data;
  const list = revisions.data;
  const hasDraft = list.some((r) => r.status === "draft");

  return (
    <>
      <div>
        <p className="text-sm text-slate-500">
          <Link to="/projects" className="underline">
            Projects
          </Link>{" "}
          /{" "}
          <Link to={`/projects/${p.id}`} className="underline">
            {p.project_number}
          </Link>{" "}
          / Design
        </p>
        <h1 className="text-2xl font-semibold">Design revisions — {p.name}</h1>
      </div>
      {p.jurisdiction.verified_status !== "verified" ? (
        <Alert tone="warning">
          <strong>{UNVERIFIED_LABEL}.</strong> Nothing on this page is a compliance check or an
          approval. Engineering review is required before anything is issued.
        </Alert>
      ) : null}

      {list.length === 0 ? (
        <Card title="No design revision yet">
          {canEdit ? (
            <NewRevisionForm
              orgId={orgId}
              projectId={projectId}
              first
              onCreated={(r) => {
                setSelected(r.id);
                void refresh(r);
              }}
            />
          ) : (
            <p className="text-sm text-slate-600">
              No design has been started for this project yet.
            </p>
          )}
        </Card>
      ) : (
        <>
          <Card
            title="Revisions"
            actions={
              canEdit && !creating ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setCreating(true);
                  }}
                >
                  New revision
                </Button>
              ) : null
            }
          >
            <div className="space-y-4">
              {creating ? (
                <NewRevisionForm
                  orgId={orgId}
                  projectId={projectId}
                  first={false}
                  onCreated={(r) => {
                    setCreating(false);
                    setSelected(r.id);
                    void refresh(r);
                  }}
                />
              ) : null}
              {!hasDraft && !creating ? (
                <p className="text-sm text-slate-600">
                  No revision is open for editing. Create a new revision to make changes.
                </p>
              ) : null}
              <ul className="divide-y divide-slate-100 text-sm">
                {list.map((r) => (
                  <li key={r.id}>
                    <button
                      type="button"
                      aria-current={r.id === currentId ? "true" : undefined}
                      onClick={() => {
                        setSelected(r.id);
                      }}
                      className={`flex w-full flex-wrap items-center justify-between gap-2 px-2 py-2 text-left ${r.id === currentId ? "bg-slate-100" : ""}`}
                    >
                      <span>
                        <span className="font-semibold">{r.revision_code}</span>
                        <span className="ml-2">{r.revision_reason}</span>
                        <span className="ml-2 text-slate-500">
                          {CHANGE_SOURCE_LABELS[r.change_source]} · {r.equipment_count} item
                          {r.equipment_count === 1 ? "" : "s"}
                          {r.created_by ? ` · ${r.created_by.full_name}` : ""}
                        </span>
                      </span>
                      <Badge tone={r.status === "draft" ? "neutral" : "warning"}>
                        {REVISION_STATUS_LABELS[r.status]}
                      </Badge>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </Card>

          {revision.isPending ? (
            <p className="text-slate-600">Loading revision…</p>
          ) : revision.isError ? (
            <Alert tone="error">{errorText(revision.error)}</Alert>
          ) : (
            <div key={revision.data.id + revision.data.status} className="space-y-6">
              <h2 className="text-xl font-semibold">
                {revision.data.revision_code}{" "}
                <span className="text-base font-normal text-slate-600">
                  ({REVISION_STATUS_LABELS[revision.data.status]})
                </span>
              </h2>
              {revision.data.warnings.length > 0 ? (
                <Alert tone="warning">
                  <p className="font-semibold">Engineer review required</p>
                  <ul className="ml-4 list-disc">
                    {revision.data.warnings.map((w) => (
                      <li key={w.code}>{w.message}</li>
                    ))}
                  </ul>
                </Alert>
              ) : null}
              <ConfigurationSection
                orgId={orgId}
                projectId={projectId}
                revision={revision.data}
                canEdit={canEdit}
                onSaved={(r) => {
                  void refresh(r);
                }}
              />
              <EquipmentSection
                orgId={orgId}
                projectId={projectId}
                revision={revision.data}
                canEdit={canEdit}
                onChanged={(r) => {
                  void refresh(r);
                }}
              />
              <StringLayout
                orgId={orgId}
                projectId={projectId}
                revision={revision.data}
                canEdit={canEdit}
                onChanged={(r) => {
                  void refresh(r);
                }}
              />
              {can("calculations.read") ? (
                <CalculationPanel orgId={orgId} projectId={projectId} revision={revision.data} />
              ) : null}
              <CableRuns
                orgId={orgId}
                projectId={projectId}
                revision={revision.data}
                countryCode={p.country_code}
                canEdit={canEdit}
                onChanged={(r) => {
                  void refresh(r);
                }}
              />
              {can("calculations.read") ? (
                <CalculationPanel
                  orgId={orgId}
                  projectId={projectId}
                  revision={revision.data}
                  module="cables"
                />
              ) : null}
              {can("documents.read") ? (
                <DocumentPackages orgId={orgId} projectId={projectId} revision={revision.data} />
              ) : null}
              {can("qa.read") ? (
                <ReviewPanel orgId={orgId} projectId={projectId} revision={revision.data} />
              ) : null}
              {can("documents.read") ? (
                <IssuePanel orgId={orgId} projectId={projectId} revision={revision.data} />
              ) : null}
            </div>
          )}

          {list.length > 1 ? (
            <CompareSection orgId={orgId} projectId={projectId} revisions={list} />
          ) : null}
        </>
      )}
    </>
  );
}
