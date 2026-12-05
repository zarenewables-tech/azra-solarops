import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  calculationsApi,
  designApi,
  type CalcCheck,
  type CalcModule,
  type CheckStatus,
  type Revision,
  type RunDetail,
} from "../api/equipment";
import { EQUIPMENT_TYPE_LABELS, SOURCE_LABELS } from "../api/equipmentLabels";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { VerificationBadge } from "./EquipmentPage";

const STATUS_TONE: Record<CheckStatus, "success" | "danger" | "warning" | "neutral"> = {
  PASS: "success",
  FAIL: "danger",
  WARNING: "warning",
  "NOT CHECKED": "neutral",
  "NOT APPLICABLE": "neutral",
};
const STATUS_ORDER: CheckStatus[] = ["FAIL", "WARNING", "NOT CHECKED", "PASS", "NOT APPLICABLE"];

export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  return <Badge tone={STATUS_TONE[status]}>{status}</Badge>;
}

/** "module:Name" → "Name (module)" for readable scope headings. */
function scopeLabel(scope: string): string {
  const i = scope.indexOf(":");
  if (i < 0) return scope === "system" ? "Whole system" : scope;
  const kind = scope.slice(0, i);
  const rest = scope.slice(i + 1);
  const names: Record<string, string> = {
    module: "Module",
    pair: "Inverter + module",
    string: "String group",
    mppt: "MPPT",
    inverter: "Inverter",
    cable: "Cable run",
  };
  return `${names[kind] ?? kind}: ${rest}`;
}

function groupByScope<T extends { scope: string }>(items: T[]): [string, T[]][] {
  const map = new Map<string, T[]>();
  for (const item of items) map.set(item.scope, [...(map.get(item.scope) ?? []), item]);
  return [...map.entries()];
}

// ---- string layout ------------------------------------------------------------------------

export function StringLayout({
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
  const inverters = revision.equipment.filter((e) => e.equipment_type === "inverter");
  const modules = revision.equipment.filter((e) => e.equipment_type === "module");
  const label = (id: string) => {
    const e = revision.equipment.find((x) => x.id === id);
    return e ? `${e.tag ? `${e.tag}: ` : ""}${e.manufacturer} ${e.model}` : "";
  };
  const [inverterChoice, setInverter] = useState("");
  const [moduleChoice, setModule] = useState("");
  // Fall back to the first item when the choice is empty or was removed from the revision.
  const inverter = inverters.some((i) => i.id === inverterChoice)
    ? inverterChoice
    : (inverters[0]?.id ?? "");
  const module = modules.some((m) => m.id === moduleChoice) ? moduleChoice : (modules[0]?.id ?? "");
  const [mppt, setMppt] = useState("1");
  const [length, setLength] = useState("");
  const [parallel, setParallel] = useState("1");
  const add = useMutation({
    mutationFn: () =>
      designApi.addString(orgId, projectId, revision.id, {
        inverter_snapshot_id: inverter,
        module_snapshot_id: module,
        mppt_number: Number(mppt),
        modules_per_string: Number(length),
        parallel_string_count: Number(parallel),
      }),
    onSuccess: (r) => {
      setLength("");
      onChanged(r);
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => designApi.removeString(orgId, projectId, revision.id, id),
    onSuccess: () => {
      onChanged();
    },
  });
  const ready =
    inverter && module && Number(mppt) >= 1 && Number(length) >= 1 && Number(parallel) >= 1;

  return (
    <Card title="String layout">
      <div className="space-y-4">
        <p className="text-xs text-slate-600">
          Each row is a group of identical strings on one MPPT. The layout repeats on every unit of
          an inverter entry (for example, an entry with quantity 3 has this layout on each of the 3
          inverters).
        </p>
        {revision.strings.length === 0 ? (
          <p className="text-sm text-slate-600">No strings defined yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th scope="col" className="py-1 pr-3">
                    Inverter
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    MPPT
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Module
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Modules per string
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Parallel strings
                  </th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {revision.strings.map((s) => (
                  <tr key={s.id} className="border-t border-slate-100">
                    <td className="py-1 pr-3">{s.inverter_label}</td>
                    <td className="py-1 pr-3">{s.mppt_number}</td>
                    <td className="py-1 pr-3">{s.module_label}</td>
                    <td className="py-1 pr-3">{s.modules_per_string}</td>
                    <td className="py-1 pr-3">{s.parallel_string_count}</td>
                    <td className="py-1 text-right">
                      {editable ? (
                        <Button
                          variant="secondary"
                          busy={remove.isPending && remove.variables === s.id}
                          onClick={() => {
                            remove.mutate(s.id);
                          }}
                        >
                          Remove
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
        {editable ? (
          inverters.length === 0 || modules.length === 0 ? (
            <p className="text-sm text-slate-600">
              Add at least one module and one inverter to this revision to define strings.
            </p>
          ) : (
            <form
              className="grid items-end gap-3 sm:grid-cols-3 lg:grid-cols-6"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                add.mutate();
              }}
            >
              <SelectField
                label="Inverter"
                value={inverter}
                onChange={setInverter}
                options={inverters.map((i) => ({ value: i.id, label: label(i.id) }))}
              />
              <TextField
                label="MPPT number"
                inputMode="numeric"
                value={mppt}
                onChange={(e) => {
                  setMppt(e.target.value);
                }}
              />
              <SelectField
                label="Module"
                value={module}
                onChange={setModule}
                options={modules.map((m) => ({ value: m.id, label: label(m.id) }))}
              />
              <TextField
                label="Modules per string"
                inputMode="numeric"
                value={length}
                onChange={(e) => {
                  setLength(e.target.value);
                }}
              />
              <TextField
                label="Parallel strings"
                inputMode="numeric"
                value={parallel}
                onChange={(e) => {
                  setParallel(e.target.value);
                }}
              />
              <Button type="submit" busy={add.isPending} disabled={!ready}>
                Add strings
              </Button>
              {add.isError ? (
                <div className="sm:col-span-3 lg:col-span-6">
                  <Alert tone="error">{errorText(add.error)}</Alert>
                </div>
              ) : null}
            </form>
          )
        ) : null}
      </div>
    </Card>
  );
}

// ---- results ------------------------------------------------------------------------------

function ChecksTable({ checks }: { checks: CalcCheck[] }) {
  const sorted = [...checks].sort(
    (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status),
  );
  return (
    <div className="space-y-4">
      {groupByScope(sorted).map(([scope, items]) => (
        <section key={scope}>
          <h4 className="mb-1 text-sm font-semibold">{scopeLabel(scope)}</h4>
          <ul className="divide-y divide-slate-100 text-sm">
            {items.map((c) => (
              <li key={c.key} className="flex flex-wrap items-start gap-3 py-2">
                <CheckStatusBadge status={c.status} />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{c.label}</p>
                  <p className="text-slate-600">{c.explanation}</p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function RunView({
  orgId,
  projectId,
  revisionId,
  run,
}: {
  orgId: string;
  projectId: string;
  revisionId: string;
  run: RunDetail;
}) {
  const reproduce = useMutation({
    mutationFn: () => calculationsApi.reproduce(orgId, projectId, revisionId, run.id),
  });
  const out = run.output;
  return (
    <div className="space-y-5">
      <Alert tone="warning">
        <strong>{run.worksheet_label}.</strong> A PASS is a calculation check only, not an approval.
        Engineer review and sign-off are required before anything is issued.
      </Alert>
      {run.inputs_changed_since ? (
        <Alert tone="warning">
          Inputs have changed since this calculation. Run it again before relying on it.
        </Alert>
      ) : null}
      <dl className="grid gap-2 text-xs text-slate-600 sm:grid-cols-3">
        <div>
          <dt className="font-semibold">Calculated</dt>
          <dd>
            {new Date(run.created_at).toLocaleString()}
            {run.created_by ? ` by ${run.created_by.full_name}` : ""}
          </dd>
        </div>
        <div>
          <dt className="font-semibold">Calculation / engine version</dt>
          <dd>
            {run.module_key} {run.calculation_version} · engine {run.engine_version} · build{" "}
            {run.git_commit.slice(0, 12)}
          </dd>
        </div>
        <div>
          <dt className="font-semibold">Rule pack</dt>
          <dd>
            {run.provenance.rule_pack
              ? `${run.provenance.rule_pack.name} v${run.provenance.rule_pack.version}` +
                ` (effective ${run.provenance.rule_pack.effective_from ?? "—"}; content` +
                ` ${(run.provenance.rule_pack.content_sha256 ?? "").slice(0, 12)})`
              : run.rule_pack_id
                ? `${run.rule_pack_id} v${run.rule_pack_version ?? ""}`
                : "None selected for this project — checks that need jurisdiction values are NOT CHECKED"}
          </dd>
        </div>
      </dl>

      {run.status === "failed" ? (
        <Alert tone="error">
          The calculation could not run because some inputs are not valid:
          <ul className="ml-4 list-disc">
            {run.errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {out ? (
        <>
          <div className="flex flex-wrap gap-2">
            {STATUS_ORDER.map((s) =>
              run.status_counts[s] ? (
                <span key={s} className="flex items-center gap-1 text-sm">
                  <CheckStatusBadge status={s} /> × {run.status_counts[s]}
                </span>
              ) : null,
            )}
          </div>
          {out.warnings.length > 0 ? (
            <Alert tone="warning">
              <ul className="ml-4 list-disc">
                {out.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </Alert>
          ) : null}
          {out.unresolved_inputs.length > 0 ? (
            <Alert tone="info">
              <strong>Engineer review required — unresolved inputs:</strong>{" "}
              {out.unresolved_inputs.join(", ")}
            </Alert>
          ) : null}

          <section>
            <h3 className="mb-2 text-base font-semibold">Checks</h3>
            <ChecksTable checks={out.checks} />
          </section>

          <section>
            <h3 className="mb-2 text-base font-semibold">Calculated values</h3>
            {groupByScope(out.values).map(([scope, items]) => (
              <div key={scope} className="mb-3 overflow-x-auto">
                <table className="w-full text-sm">
                  <caption className="mb-1 text-left text-sm font-semibold">
                    {scopeLabel(scope)}
                  </caption>
                  <tbody>
                    {items.map((v) => (
                      <tr key={v.key} className="border-t border-slate-100 align-top">
                        <th scope="row" className="py-1 pr-3 text-left font-normal">
                          {v.label}
                          {v.formula ? (
                            <span className="block font-mono text-xs text-slate-500">
                              {v.formula}
                            </span>
                          ) : null}
                        </th>
                        <td className="py-1 whitespace-nowrap">
                          {v.value === null ? (
                            <span className="text-amber-900">
                              Not calculated — missing {v.missing.join(", ")}
                            </span>
                          ) : (
                            `${v.value} ${v.unit}`
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </section>
        </>
      ) : null}

      <section>
        <h3 className="mb-2 text-base font-semibold">Input sources</h3>
        {run.provenance.temperatures ? (
          <p className="mb-2 text-sm text-slate-600">
            Design temperatures from: {run.provenance.temperatures.source ?? "not entered"}
          </p>
        ) : null}
        {run.provenance.equipment ? (
          <ul className="divide-y divide-slate-100 text-sm">
            {run.provenance.equipment.map((e) => (
              <li key={e.ref} className="flex flex-wrap items-center gap-2 py-1">
                <span className="font-medium">{e.label}</span>
                <span className="text-slate-500">
                  {EQUIPMENT_TYPE_LABELS[e.equipment_type]} · {SOURCE_LABELS[e.source_type]}
                  {e.datasheet_revision ? ` · datasheet rev ${e.datasheet_revision}` : ""}
                  {e.datasheet_file_id ? "" : " · no datasheet"}
                </span>
                <VerificationBadge status={e.verified_status} />
              </li>
            ))}
          </ul>
        ) : null}
        {run.provenance.cable_tables ? (
          run.provenance.cable_tables.length === 0 ? (
            <p className="text-sm text-slate-600">No cable table was used.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {run.provenance.cable_tables.map((t) => (
                <li key={t.ref} className="flex flex-wrap items-center gap-2 py-1">
                  <span className="font-medium">{t.name}</span>
                  <span className="text-slate-500">
                    {t.country_code} · {t.source_reference}
                    {t.source_file_id ? "" : " · no source document"}
                  </span>
                  <VerificationBadge status={t.verification_status} />
                </li>
              ))}
            </ul>
          )
        ) : null}
        {run.provenance.cable_runs && Object.keys(run.provenance.cable_runs).length > 0 ? (
          <ul className="mt-2 text-sm text-slate-600">
            {Object.entries(run.provenance.cable_runs).map(([tag, c]) => (
              <li key={tag}>
                <span className="font-medium text-slate-800">{tag}</span>
                {c.from || c.to ? ` (${c.from || "?"} → ${c.to || "?"})` : ""}: design current basis
                — {c.design_current_basis || "not entered"}
              </li>
            ))}
          </ul>
        ) : null}
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-slate-600">
            Exact input snapshot (SHA-256 {run.input_sha256.slice(0, 16)}…)
          </summary>
          <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-50 p-2">
            {JSON.stringify(run.input_snapshot, null, 2)}
          </pre>
        </details>
      </section>

      <div className="space-y-2">
        <Button
          variant="secondary"
          busy={reproduce.isPending}
          onClick={() => {
            reproduce.mutate();
          }}
        >
          Check reproducibility
        </Button>
        {reproduce.isError ? <Alert tone="error">{errorText(reproduce.error)}</Alert> : null}
        {reproduce.data ? (
          reproduce.data.reproduced ? (
            <Alert tone="success">
              Recalculated from the stored inputs with engine {reproduce.data.engine_version_now}:
              identical results.
            </Alert>
          ) : (
            <Alert tone="warning">
              Recalculating from the stored inputs gives different results (
              {reproduce.data.differences.join(", ")}). The engine has changed since this run
              (calculation version {reproduce.data.calculation_version_at_run} →{" "}
              {reproduce.data.calculation_version_now}).
            </Alert>
          )
        ) : null}
      </div>
    </div>
  );
}

const MODULE_TEXT: Record<CalcModule, { title: string; description: string }> = {
  pv_strings: {
    title: "PV string calculation",
    description:
      "Temperature-corrected voltages, string-length limits, MPPT and inverter checks (blueprint " +
      "section 11). Every run is stored permanently with its exact inputs.",
  },
  cables: {
    title: "Cable calculation",
    description:
      "Voltage drop, current rating after the derating factors you entered, and the optional " +
      "short-circuit withstand check (blueprint section 12). Values come only from your cable " +
      "tables. Every run is stored permanently with its exact inputs.",
  },
};

export function CalculationPanel({
  orgId,
  projectId,
  revision,
  module = "pv_strings",
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
  module?: CalcModule;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const key = ["calculations", orgId, projectId, revision.id];
  const allRuns = useQuery({
    queryKey: key,
    queryFn: () => calculationsApi.list(orgId, projectId, revision.id),
  });
  const moduleRuns = allRuns.data?.filter((r) => r.module_key === module) ?? [];
  const [selected, setSelected] = useState<string | null>(null);
  const currentId = selected ?? moduleRuns[0]?.id ?? null;
  const run = useQuery({
    queryKey: [...key, currentId],
    queryFn: () => calculationsApi.get(orgId, projectId, revision.id, currentId ?? ""),
    enabled: Boolean(currentId),
  });
  const start = useMutation({
    mutationFn: () => calculationsApi.run(orgId, projectId, revision.id, module),
    onSuccess: async (r) => {
      qc.setQueryData([...key, r.id], r);
      setSelected(r.id);
      await qc.invalidateQueries({ queryKey: key, exact: true });
    },
  });

  return (
    <Card
      title={MODULE_TEXT[module].title}
      actions={
        can("calculations.run") ? (
          <Button
            busy={start.isPending}
            onClick={() => {
              start.mutate();
            }}
          >
            Run calculation
          </Button>
        ) : null
      }
    >
      <div className="space-y-4">
        <p className="text-xs text-slate-600">{MODULE_TEXT[module].description}</p>
        {start.isError ? <Alert tone="error">{errorText(start.error)}</Alert> : null}
        {allRuns.isPending ? (
          <p className="text-sm text-slate-600">Loading calculations…</p>
        ) : allRuns.isError ? (
          <Alert tone="error">{errorText(allRuns.error)}</Alert>
        ) : moduleRuns.length === 0 ? (
          <p className="text-sm text-slate-600">No calculation has been run for this revision.</p>
        ) : (
          <>
            {moduleRuns.length > 1 ? (
              <SelectField
                label="Run"
                value={currentId ?? ""}
                onChange={setSelected}
                options={moduleRuns.map((r) => ({
                  value: r.id,
                  label: `${new Date(r.created_at).toLocaleString()}${r.inputs_changed_since ? " (inputs changed since)" : ""}`,
                }))}
                className="sm:w-96"
              />
            ) : null}
            {run.isPending ? (
              <p className="text-sm text-slate-600">Loading results…</p>
            ) : run.isError ? (
              <Alert tone="error">{errorText(run.error)}</Alert>
            ) : (
              <RunView
                orgId={orgId}
                projectId={projectId}
                revisionId={revision.id}
                run={run.data}
              />
            )}
          </>
        )}
      </div>
    </Card>
  );
}
