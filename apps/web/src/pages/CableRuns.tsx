import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import {
  cableTablesApi,
  designApi,
  type CableRun,
  type CableRunInput,
  type CircuitKind,
  type CircuitPhase,
  type DeratingFactor,
  type Revision,
} from "../api/equipment";
import { CIRCUIT_KIND_LABELS, PHASE_LABELS } from "../api/equipmentLabels";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

/** Form state: every number is kept as typed (decimal text) and sent as a string. */
type FormState = Omit<CableRunInput, "derating_factors"> & { derating_factors: DeratingFactor[] };

const EMPTY: FormState = {
  tag: "",
  circuit_kind: "dc_string",
  phase: "dc",
  from_label: "",
  to_label: "",
  one_way_length_m: null,
  design_current_a: null,
  design_current_basis: "",
  nominal_voltage_v: null,
  power_factor: null,
  cable_table_id: null,
  cable_table_row_id: null,
  derating_factors: [],
  voltage_drop_limit_pct: null,
  voltage_drop_limit_source: null,
  fault_current_a: null,
  clearing_time_s: null,
  k_value: null,
  k_source: null,
  notes: null,
};

function fromRun(r: CableRun): FormState {
  return {
    tag: r.tag,
    circuit_kind: r.circuit_kind,
    phase: r.phase,
    from_label: r.from_label,
    to_label: r.to_label,
    one_way_length_m: r.one_way_length_m,
    design_current_a: r.design_current_a,
    design_current_basis: r.design_current_basis,
    nominal_voltage_v: r.nominal_voltage_v,
    power_factor: r.power_factor,
    cable_table_id: r.cable_table_id,
    cable_table_row_id: r.cable_table_row_id,
    derating_factors: r.derating_factors,
    voltage_drop_limit_pct: r.voltage_drop_limit_pct,
    voltage_drop_limit_source: r.voltage_drop_limit_source,
    fault_current_a: r.fault_current_a,
    clearing_time_s: r.clearing_time_s,
    k_value: r.k_value,
    k_source: r.k_source,
    notes: r.notes,
  };
}

/** Empty text becomes null so the API sees "not entered", never zero. */
function toInput(f: FormState): CableRunInput {
  const n = (v: string | null) => (v === null || v.trim() === "" ? null : v.trim());
  return {
    ...f,
    tag: f.tag.trim(),
    one_way_length_m: n(f.one_way_length_m),
    design_current_a: n(f.design_current_a),
    nominal_voltage_v: n(f.nominal_voltage_v),
    power_factor: f.phase === "dc" ? null : n(f.power_factor),
    voltage_drop_limit_pct: n(f.voltage_drop_limit_pct),
    voltage_drop_limit_source: n(f.voltage_drop_limit_source),
    fault_current_a: n(f.fault_current_a),
    clearing_time_s: n(f.clearing_time_s),
    k_value: n(f.k_value),
    k_source: n(f.k_source),
    notes: n(f.notes),
    derating_factors: f.derating_factors.map((d) => ({
      name: d.name.trim(),
      factor: d.factor.trim(),
      source: d.source.trim(),
    })),
  };
}

function CableRunForm({
  orgId,
  projectId,
  revision,
  countryCode,
  editing,
  onDone,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
  countryCode: string;
  editing: CableRun | null;
  onDone: (r?: Revision) => void;
}) {
  const [f, setF] = useState<FormState>(editing ? fromRun(editing) : EMPTY);
  const set = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setF((prev) => ({ ...prev, [key]: value }));
  };
  const country = countryCode === "US" ? "US" : "IN";
  const tables = useQuery({
    queryKey: ["cable-tables", orgId, country],
    queryFn: () => cableTablesApi.list(orgId, { country }),
  });
  const table = useQuery({
    queryKey: ["cable-table", orgId, f.cable_table_id],
    queryFn: () => cableTablesApi.get(orgId, f.cable_table_id ?? ""),
    enabled: Boolean(f.cable_table_id),
  });
  const save = useMutation({
    mutationFn: () =>
      editing
        ? designApi.saveCableRun(orgId, projectId, revision.id, editing.id, toInput(f))
        : designApi.addCableRun(orgId, projectId, revision.id, toInput(f)),
    onSuccess: (r) => {
      onDone(r);
    },
  });
  const text = (key: keyof FormState) => (f[key] as string | null) ?? "";
  const field = (key: keyof FormState) => ({
    value: text(key),
    onChange: (e: { target: { value: string } }) => {
      set(key, e.target.value as never);
    },
  });
  const ac = f.phase !== "dc";

  return (
    <form
      className="space-y-4 rounded-md border border-slate-200 p-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h3 className="text-sm font-semibold">
        {editing ? `Edit cable run ${editing.tag}` : "Add a cable run"}
      </h3>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <TextField label="Tag" required {...field("tag")} hint="For example C1 or DC-01." />
        <SelectField
          label="Circuit"
          value={f.circuit_kind}
          onChange={(v) => {
            set("circuit_kind", v as CircuitKind);
          }}
          options={Object.entries(CIRCUIT_KIND_LABELS).map(([value, label]) => ({ value, label }))}
        />
        <SelectField
          label="System"
          value={f.phase}
          onChange={(v) => {
            set("phase", v as CircuitPhase);
          }}
          options={Object.entries(PHASE_LABELS).map(([value, label]) => ({ value, label }))}
        />
        <TextField label="One-way length (m)" inputMode="decimal" {...field("one_way_length_m")} />
        <TextField label="From" {...field("from_label")} />
        <TextField label="To" {...field("to_label")} />
        <TextField label="Design current (A)" inputMode="decimal" {...field("design_current_a")} />
        <TextField
          label="Design current basis"
          {...field("design_current_basis")}
          hint="Where the current comes from (for example the engineer's load or Isc basis)."
        />
        <TextField
          label="Nominal voltage (V)"
          inputMode="decimal"
          {...field("nominal_voltage_v")}
        />
        {ac ? (
          <TextField label="Power factor" inputMode="decimal" {...field("power_factor")} />
        ) : null}
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Cable</legend>
        {tables.isPending ? (
          <p className="text-sm text-slate-600">Loading cable tables…</p>
        ) : tables.isError ? (
          <Alert tone="error">{errorText(tables.error)}</Alert>
        ) : tables.data.length === 0 ? (
          <Alert tone="warning">
            No {country} cable table has been entered yet, so the current-rating check will show
            “ampacity data unavailable — engineer selection required”.{" "}
            <Link to="/equipment/cable-tables" className="underline">
              Enter a cable table
            </Link>
            .
          </Alert>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField
              label="Cable table"
              value={f.cable_table_id ?? ""}
              onChange={(v) => {
                setF((prev) => ({ ...prev, cable_table_id: v || null, cable_table_row_id: null }));
              }}
              options={[
                { value: "", label: "None — engineer selection required" },
                ...tables.data.map((t) => ({
                  value: t.id,
                  label: `${t.name}${t.verification_status === "verified" ? "" : " (unverified)"}`,
                })),
              ]}
            />
            {f.cable_table_id ? (
              table.isPending ? (
                <p className="text-sm text-slate-600">Loading sizes…</p>
              ) : table.isError ? (
                <Alert tone="error">{errorText(table.error)}</Alert>
              ) : (
                <SelectField
                  label="Conductor size"
                  value={f.cable_table_row_id ?? ""}
                  onChange={(v) => {
                    set("cable_table_row_id", v || null);
                  }}
                  options={[
                    { value: "", label: "Not chosen yet" },
                    ...table.data.rows.map((r) => ({
                      value: r.id,
                      label: `${r.size_label} (${r.area_mm2} mm²)`,
                    })),
                  ]}
                />
              )
            ) : null}
          </div>
        )}
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Derating factors</legend>
        <p className="text-xs text-slate-600">
          Enter every factor that applies, each with its source (table and edition). The software
          has no built-in factors; with no active rule pack the current-rating result is at best a
          WARNING for engineer review.
        </p>
        {f.derating_factors.map((d, i) => (
          <div key={i} className="grid items-end gap-2 sm:grid-cols-[2fr_1fr_3fr_auto]">
            <TextField
              label={`Factor ${String(i + 1)} name`}
              value={d.name}
              onChange={(e) => {
                const next = [...f.derating_factors];
                next[i] = { ...d, name: e.target.value };
                set("derating_factors", next);
              }}
            />
            <TextField
              label="Value"
              inputMode="decimal"
              value={d.factor}
              onChange={(e) => {
                const next = [...f.derating_factors];
                next[i] = { ...d, factor: e.target.value };
                set("derating_factors", next);
              }}
            />
            <TextField
              label="Source"
              value={d.source}
              onChange={(e) => {
                const next = [...f.derating_factors];
                next[i] = { ...d, source: e.target.value };
                set("derating_factors", next);
              }}
            />
            <Button
              variant="secondary"
              onClick={() => {
                set(
                  "derating_factors",
                  f.derating_factors.filter((_, j) => j !== i),
                );
              }}
            >
              Remove
            </Button>
          </div>
        ))}
        <Button
          variant="secondary"
          onClick={() => {
            set("derating_factors", [...f.derating_factors, { name: "", factor: "", source: "" }]);
          }}
        >
          Add derating factor
        </Button>
      </fieldset>

      <fieldset className="grid gap-3 sm:grid-cols-2">
        <legend className="mb-2 text-sm font-semibold">Voltage-drop limit</legend>
        <TextField
          label="Limit (%)"
          inputMode="decimal"
          {...field("voltage_drop_limit_pct")}
          hint="Leave empty if not set; the check then shows NOT CHECKED."
        />
        <TextField
          label="Limit source"
          {...field("voltage_drop_limit_source")}
          hint="Design basis, client specification or code reference."
        />
      </fieldset>

      <fieldset className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <legend className="mb-2 text-sm font-semibold">
          Short-circuit withstand (optional, adiabatic check only)
        </legend>
        <TextField label="Fault current (A)" inputMode="decimal" {...field("fault_current_a")} />
        <TextField label="Clearing time (s)" inputMode="decimal" {...field("clearing_time_s")} />
        <TextField label="k value" inputMode="decimal" {...field("k_value")} />
        <TextField label="k value source" {...field("k_source")} />
      </fieldset>

      {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" busy={save.isPending} disabled={!f.tag.trim()}>
          {editing ? "Save cable run" : "Add cable run"}
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            onDone();
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function CableRuns({
  orgId,
  projectId,
  revision,
  countryCode,
  canEdit,
  onChanged,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
  countryCode: string;
  canEdit: boolean;
  onChanged: (r?: Revision) => void;
}) {
  const editable = revision.editable && canEdit;
  const [mode, setMode] = useState<
    { kind: "closed" } | { kind: "add" } | { kind: "edit"; run: CableRun }
  >({ kind: "closed" });
  const remove = useMutation({
    mutationFn: (id: string) => designApi.removeCableRun(orgId, projectId, revision.id, id),
    onSuccess: () => {
      onChanged();
    },
  });

  return (
    <Card
      title="Cable runs"
      actions={
        editable && mode.kind === "closed" ? (
          <Button
            variant="secondary"
            onClick={() => {
              setMode({ kind: "add" });
            }}
          >
            Add cable run
          </Button>
        ) : null
      }
    >
      <div className="space-y-4">
        {revision.cable_runs.length === 0 ? (
          <p className="text-sm text-slate-600">No cable runs defined yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th scope="col" className="py-1 pr-3">
                    Tag
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Circuit
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Length
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Current
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Cable
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    VD limit
                  </th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {revision.cable_runs.map((c) => (
                  <tr key={c.id} className="border-t border-slate-100 align-top">
                    <td className="py-1 pr-3 font-medium">{c.tag}</td>
                    <td className="py-1 pr-3">
                      {CIRCUIT_KIND_LABELS[c.circuit_kind]} · {PHASE_LABELS[c.phase]}
                      {c.from_label || c.to_label ? (
                        <span className="block text-xs text-slate-500">
                          {c.from_label || "?"} → {c.to_label || "?"}
                        </span>
                      ) : null}
                    </td>
                    <td className="py-1 pr-3">
                      {c.one_way_length_m ? `${c.one_way_length_m} m` : "—"}
                    </td>
                    <td className="py-1 pr-3">
                      {c.design_current_a ? `${c.design_current_a} A` : "—"}
                    </td>
                    <td className="py-1 pr-3">
                      {c.cable_table_name ? (
                        <>
                          {c.size_label ?? "size not chosen"}
                          <span className="block text-xs text-slate-500">{c.cable_table_name}</span>
                          {c.cable_table_status !== "verified" ? (
                            <Badge tone="warning">Table unverified</Badge>
                          ) : null}
                        </>
                      ) : (
                        <Badge tone="warning">No cable table</Badge>
                      )}
                    </td>
                    <td className="py-1 pr-3">
                      {c.voltage_drop_limit_pct ? `${c.voltage_drop_limit_pct} %` : "—"}
                    </td>
                    <td className="py-1 text-right whitespace-nowrap">
                      {editable ? (
                        <span className="inline-flex gap-2">
                          <Button
                            variant="secondary"
                            onClick={() => {
                              setMode({ kind: "edit", run: c });
                            }}
                          >
                            Edit
                          </Button>
                          <Button
                            variant="secondary"
                            busy={remove.isPending && remove.variables === c.id}
                            onClick={() => {
                              remove.mutate(c.id);
                            }}
                          >
                            Remove
                          </Button>
                        </span>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
        {editable && mode.kind !== "closed" ? (
          <CableRunForm
            key={mode.kind === "edit" ? mode.run.id : "new"}
            orgId={orgId}
            projectId={projectId}
            revision={revision}
            countryCode={countryCode}
            editing={mode.kind === "edit" ? mode.run : null}
            onDone={(r) => {
              setMode({ kind: "closed" });
              if (r) onChanged(r);
            }}
          />
        ) : null}
      </div>
    </Card>
  );
}
