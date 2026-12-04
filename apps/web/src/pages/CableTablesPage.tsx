import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  cableTablesApi,
  equipmentApi,
  type CableTable,
  type CableTableInput,
  type ConductorMaterial,
} from "../api/equipment";
import { MATERIAL_LABELS } from "../api/equipmentLabels";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { VerificationBadge } from "./EquipmentPage";

const COUNTRY_LABELS = { IN: "India", US: "United States" } as const;

const EMPTY_TABLE: CableTableInput = {
  name: "",
  country_code: "IN",
  source_reference: "",
  conductor_material: "copper",
  insulation: "",
  conductor_temp_rating_c: null,
  installation_method: "",
  ampacity_basis: "",
  resistance_basis: "",
};

function NewTableForm({ orgId, onCreated }: { orgId: string; onCreated: (t: CableTable) => void }) {
  const [f, setF] = useState<CableTableInput>(EMPTY_TABLE);
  const create = useMutation({
    mutationFn: () =>
      cableTablesApi.create(orgId, {
        ...f,
        conductor_temp_rating_c: f.conductor_temp_rating_c?.trim() || null,
      }),
    onSuccess: onCreated,
  });
  const text = (key: keyof CableTableInput) => ({
    value: f[key] ?? "",
    onChange: (e: { target: { value: string } }) => {
      setF((prev) => ({ ...prev, [key]: e.target.value }));
    },
  });
  const ready =
    f.name.trim() &&
    f.source_reference.trim() &&
    f.insulation.trim() &&
    f.installation_method.trim();
  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <Alert tone="info">
        Type the values exactly as printed in the source document (a standard&apos;s table or a
        manufacturer&apos;s datasheet) and attach that document. The software ships no cable data; a
        table is used as unverified (WARNING at best) until an engineer verifies it.
      </Alert>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField label="Table name" required {...text("name")} />
        <SelectField
          label="Country"
          value={f.country_code}
          onChange={(v) => {
            setF((prev) => ({ ...prev, country_code: v as "IN" | "US" }));
          }}
          options={[
            { value: "IN", label: COUNTRY_LABELS.IN },
            { value: "US", label: COUNTRY_LABELS.US },
          ]}
        />
        <TextField
          label="Source reference"
          required
          {...text("source_reference")}
          hint="Publisher, document, edition and table number exactly as printed."
          className="sm:col-span-2"
        />
        <SelectField
          label="Conductor material"
          value={f.conductor_material}
          onChange={(v) => {
            setF((prev) => ({ ...prev, conductor_material: v as ConductorMaterial }));
          }}
          options={Object.entries(MATERIAL_LABELS).map(([value, label]) => ({ value, label }))}
        />
        <TextField label="Insulation" required {...text("insulation")} />
        <TextField
          label="Conductor temperature rating (°C)"
          inputMode="decimal"
          {...text("conductor_temp_rating_c")}
        />
        <TextField label="Installation method" required {...text("installation_method")} />
        <TextField
          label="Ampacity basis"
          {...text("ampacity_basis")}
          hint="Reference ambient, grouping and other conditions the source states."
        />
        <TextField
          label="Resistance / reactance basis"
          {...text("resistance_basis")}
          hint="For example AC or DC resistance and the conductor temperature it is given at."
        />
      </div>
      {create.isError ? <Alert tone="error">{errorText(create.error)}</Alert> : null}
      <Button type="submit" busy={create.isPending} disabled={!ready}>
        Create cable table
      </Button>
    </form>
  );
}

function ImportForm({ orgId, onImported }: { orgId: string; onImported: () => void }) {
  const [tablesFile, setTablesFile] = useState<File | null>(null);
  const [source, setSource] = useState<File | null>(null);
  const run = useMutation({
    mutationFn: () => {
      if (!tablesFile) throw new Error("Choose the tables file.");
      return cableTablesApi.importFile(orgId, tablesFile, source);
    },
    onSuccess: onImported,
  });
  return (
    <form
      className="space-y-3 rounded-md border border-slate-200 p-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        run.mutate();
      }}
    >
      <h3 className="text-sm font-semibold">Import tables from a file</h3>
      <p className="text-xs text-slate-600">
        Loads several tables at once from an Azra cable-tables file (.json). Every imported table
        starts unverified; an engineer must still check each one against the source document before
        verifying it. Attach the source document to link it to every imported table.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <label className="block text-sm font-medium text-slate-700" htmlFor="import-tables">
            Tables file (.json)
          </label>
          <input
            id="import-tables"
            type="file"
            accept="application/json,.json"
            className="text-sm"
            onChange={(e) => {
              setTablesFile(e.target.files?.[0] ?? null);
            }}
          />
        </div>
        <div className="space-y-1">
          <label className="block text-sm font-medium text-slate-700" htmlFor="import-source">
            Source document (optional)
          </label>
          <input
            id="import-source"
            type="file"
            accept="application/pdf,image/png,image/jpeg"
            className="text-sm"
            onChange={(e) => {
              setSource(e.target.files?.[0] ?? null);
            }}
          />
        </div>
      </div>
      {run.isError ? <Alert tone="error">{errorText(run.error)}</Alert> : null}
      {run.data ? (
        <Alert tone="success">
          Imported {run.data.created.length} table{run.data.created.length === 1 ? "" : "s"}, all
          unverified.
        </Alert>
      ) : null}
      <Button type="submit" busy={run.isPending} disabled={!tablesFile}>
        Import
      </Button>
    </form>
  );
}

type AreaMode = "mm2" | "awg" | "kcmil";

function AddRowForm({
  orgId,
  table,
  onSaved,
}: {
  orgId: string;
  table: CableTable;
  onSaved: () => void;
}) {
  const [label, setLabel] = useState("");
  const [mode, setMode] = useState<AreaMode>(table.country_code === "US" ? "awg" : "mm2");
  const [size, setSize] = useState("");
  const [amp, setAmp] = useState("");
  const [r, setR] = useState("");
  const [x, setX] = useState("");
  const add = useMutation({
    mutationFn: () =>
      cableTablesApi.addRow(orgId, table.id, {
        size_label: label.trim(),
        area_mm2: mode === "mm2" ? size.trim() : null,
        awg: mode === "awg" ? size.trim() : null,
        kcmil: mode === "kcmil" ? size.trim() : null,
        base_ampacity_a: amp.trim() || null,
        resistance_ohm_per_km: r.trim() || null,
        reactance_ohm_per_km: x.trim() || null,
      }),
    onSuccess: () => {
      setLabel("");
      setSize("");
      setAmp("");
      setR("");
      setX("");
      onSaved();
    },
  });
  return (
    <form
      className="space-y-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <div className="grid items-end gap-3 sm:grid-cols-3 lg:grid-cols-7">
        <TextField
          label="Size label"
          value={label}
          onChange={(e) => {
            setLabel(e.target.value);
          }}
        />
        <SelectField
          label="Size given as"
          value={mode}
          onChange={(v) => {
            setMode(v as AreaMode);
          }}
          options={[
            { value: "mm2", label: "mm²" },
            { value: "awg", label: "AWG" },
            { value: "kcmil", label: "kcmil" },
          ]}
        />
        <TextField
          label={mode === "mm2" ? "Area (mm²)" : mode === "awg" ? "AWG size" : "kcmil"}
          value={size}
          onChange={(e) => {
            setSize(e.target.value);
          }}
        />
        <TextField
          label="Ampacity (A)"
          inputMode="decimal"
          value={amp}
          onChange={(e) => {
            setAmp(e.target.value);
          }}
        />
        <TextField
          label="R (Ω/km)"
          inputMode="decimal"
          value={r}
          onChange={(e) => {
            setR(e.target.value);
          }}
        />
        <TextField
          label="X (Ω/km)"
          inputMode="decimal"
          value={x}
          onChange={(e) => {
            setX(e.target.value);
          }}
        />
        <Button type="submit" busy={add.isPending} disabled={!label.trim() || !size.trim()}>
          Add size
        </Button>
      </div>
      <p className="text-xs text-slate-500">
        AWG and kcmil sizes are converted to mm² exactly (ASTM B258 geometric AWG; 1 kcmil = 0.5067…
        mm²). Leave a value empty if the source does not give it; it is never assumed.
      </p>
      {add.isError ? <Alert tone="error">{errorText(add.error)}</Alert> : null}
    </form>
  );
}

function TableDetail({
  orgId,
  tableId,
  onCopied,
}: {
  orgId: string;
  tableId: string;
  onCopied: (id: string) => void;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const key = ["cable-table", orgId, tableId];
  const table = useQuery({ queryKey: key, queryFn: () => cableTablesApi.get(orgId, tableId) });
  const [note, setNote] = useState("");
  const [copyName, setCopyName] = useState("");
  const refresh = async (t?: CableTable) => {
    if (t) qc.setQueryData(key, t);
    await qc.invalidateQueries({ queryKey: key });
    await qc.invalidateQueries({ queryKey: ["cable-tables", orgId] });
  };
  const upload = useMutation({
    mutationFn: (file: File) => cableTablesApi.uploadSource(orgId, tableId, file),
    onSuccess: refresh,
  });
  const verify = useMutation({
    mutationFn: (decision: "verified" | "rejected") =>
      cableTablesApi.verify(orgId, tableId, decision, note),
    onSuccess: async (t) => {
      setNote("");
      await refresh(t);
    },
  });
  const removeRow = useMutation({
    mutationFn: (rowId: string) => cableTablesApi.removeRow(orgId, tableId, rowId),
    onSuccess: () => refresh(),
  });
  const archive = useMutation({
    mutationFn: (archived: boolean) => cableTablesApi.update(orgId, tableId, { archived }),
    onSuccess: refresh,
  });
  const copy = useMutation({
    mutationFn: () => cableTablesApi.copy(orgId, tableId, copyName.trim()),
    onSuccess: async (t) => {
      setCopyName("");
      await refresh();
      onCopied(t.id);
    },
  });

  if (table.isPending) return <p className="text-sm text-slate-600">Loading cable table…</p>;
  if (table.isError) return <Alert tone="error">{errorText(table.error)}</Alert>;
  const t = table.data;
  const canManage = can("equipment.manage");
  const editable = t.editable && canManage;

  return (
    <Card title={t.name} actions={<VerificationBadge status={t.verification_status} />}>
      <div className="space-y-4">
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="font-semibold">Country</dt>
            <dd>{COUNTRY_LABELS[t.country_code]}</dd>
          </div>
          <div>
            <dt className="font-semibold">Source</dt>
            <dd>{t.source_reference}</dd>
          </div>
          <div>
            <dt className="font-semibold">Conductor</dt>
            <dd>
              {MATERIAL_LABELS[t.conductor_material]} · {t.insulation}
              {t.conductor_temp_rating_c ? ` · ${t.conductor_temp_rating_c} °C` : ""}
            </dd>
          </div>
          <div>
            <dt className="font-semibold">Installation method</dt>
            <dd>{t.installation_method}</dd>
          </div>
          <div>
            <dt className="font-semibold">Ampacity basis</dt>
            <dd>{t.ampacity_basis || "—"}</dd>
          </div>
          <div>
            <dt className="font-semibold">Resistance / reactance basis</dt>
            <dd>{t.resistance_basis || "—"}</dd>
          </div>
          <div>
            <dt className="font-semibold">Source document</dt>
            <dd>
              {t.source_file_id ? (
                <a className="underline" href={equipmentApi.downloadUrl(orgId, t.source_file_id)}>
                  {t.source_filename ?? "Download"}
                </a>
              ) : (
                "Not attached"
              )}
            </dd>
          </div>
          {t.verified_by ? (
            <div>
              <dt className="font-semibold">Reviewed</dt>
              <dd>
                {t.verified_by.full_name}
                {t.verified_at ? `, ${new Date(t.verified_at).toLocaleString()}` : ""}
                {t.verification_note ? ` — ${t.verification_note}` : ""}
              </dd>
            </div>
          ) : null}
        </dl>
        {t.notes ? (
          <div className="text-sm">
            <p className="font-semibold">Notes</p>
            <p className="whitespace-pre-line text-slate-700">{t.notes}</p>
          </div>
        ) : null}
        {t.warnings.length > 0 ? (
          <Alert tone="warning">
            <ul className="ml-4 list-disc">
              {t.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
        {!t.editable ? (
          <Alert tone="info">
            This table is verified and locked, so results that used it stay traceable. To correct or
            extend it, make a copy; the copy starts unverified.
          </Alert>
        ) : null}

        {t.rows.length === 0 ? (
          <p className="text-sm text-slate-600">
            No sizes in this table yet. Add them from the source document below.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th scope="col" className="py-1 pr-3">
                    Size
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Area (mm²)
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    Ampacity (A)
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    R (Ω/km)
                  </th>
                  <th scope="col" className="py-1 pr-3">
                    X (Ω/km)
                  </th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {t.rows.map((r) => (
                  <tr key={r.id} className="border-t border-slate-100">
                    <td className="py-1 pr-3 font-medium">{r.size_label}</td>
                    <td className="py-1 pr-3">{r.area_mm2}</td>
                    <td className="py-1 pr-3">{r.base_ampacity_a ?? "not given"}</td>
                    <td className="py-1 pr-3">{r.resistance_ohm_per_km ?? "not given"}</td>
                    <td className="py-1 pr-3">{r.reactance_ohm_per_km ?? "not given"}</td>
                    <td className="py-1 text-right">
                      {editable ? (
                        <Button
                          variant="secondary"
                          busy={removeRow.isPending && removeRow.variables === r.id}
                          onClick={() => {
                            removeRow.mutate(r.id);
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
        {removeRow.isError ? <Alert tone="error">{errorText(removeRow.error)}</Alert> : null}
        {editable ? <AddRowForm orgId={orgId} table={t} onSaved={() => void refresh()} /> : null}

        {editable ? (
          <div className="space-y-1">
            <label className="block text-sm font-medium text-slate-700" htmlFor="cable-source">
              {t.source_file_id ? "Replace source document" : "Attach source document"}
            </label>
            <input
              id="cable-source"
              type="file"
              accept="application/pdf,image/png,image/jpeg"
              className="text-sm"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) upload.mutate(file);
                e.target.value = "";
              }}
            />
            {upload.isPending ? <p className="text-sm text-slate-600">Uploading…</p> : null}
            {upload.isError ? <Alert tone="error">{errorText(upload.error)}</Alert> : null}
          </div>
        ) : null}

        {t.editable && can("equipment.verify") ? (
          <div className="space-y-2 rounded-md border border-slate-200 p-3">
            <h3 className="text-sm font-semibold">Engineer verification</h3>
            <p className="text-xs text-slate-600">
              Verify only after checking every value against the attached source document. Verifying
              locks the table.
            </p>
            <TextAreaField
              label="Review note"
              value={note}
              onChange={(e) => {
                setNote(e.target.value);
              }}
            />
            <div className="flex gap-2">
              <Button
                busy={verify.isPending && verify.variables === "verified"}
                onClick={() => {
                  verify.mutate("verified");
                }}
              >
                Mark verified
              </Button>
              <Button
                variant="danger"
                busy={verify.isPending && verify.variables === "rejected"}
                onClick={() => {
                  verify.mutate("rejected");
                }}
              >
                Reject
              </Button>
            </div>
            {verify.isError ? <Alert tone="error">{errorText(verify.error)}</Alert> : null}
          </div>
        ) : null}

        {canManage ? (
          <div className="flex flex-wrap items-end gap-3 border-t border-slate-100 pt-3">
            <TextField
              label="Name for a copy"
              value={copyName}
              onChange={(e) => {
                setCopyName(e.target.value);
              }}
            />
            <Button
              variant="secondary"
              busy={copy.isPending}
              disabled={!copyName.trim()}
              onClick={() => {
                copy.mutate();
              }}
            >
              Make a copy
            </Button>
            <Button
              variant="secondary"
              busy={archive.isPending}
              onClick={() => {
                archive.mutate(!t.archived);
              }}
            >
              {t.archived ? "Restore" : "Archive"}
            </Button>
          </div>
        ) : null}
        {copy.isError ? <Alert tone="error">{errorText(copy.error)}</Alert> : null}
        {archive.isError ? <Alert tone="error">{errorText(archive.error)}</Alert> : null}
      </div>
    </Card>
  );
}

export function CableTablesPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const [country, setCountry] = useState<"" | "IN" | "US">("");
  const [archived, setArchived] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const tables = useQuery({
    queryKey: ["cable-tables", orgId, country || "all", archived],
    queryFn: () =>
      cableTablesApi.list(orgId, { country: country || undefined, include_archived: archived }),
    enabled: Boolean(orgId),
  });

  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold">Cable tables</h1>
        <p className="text-sm text-slate-600">
          Ampacity, resistance and reactance values your engineers enter from a named source. The
          cable calculation uses only these tables; without one, the current-rating check shows
          “ampacity data unavailable — engineer selection required”.
        </p>
      </div>
      <Card
        title="Tables"
        actions={
          can("equipment.manage") && !creating && !importing ? (
            <span className="flex gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setImporting(true);
                }}
              >
                Import from file
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  setCreating(true);
                }}
              >
                New cable table
              </Button>
            </span>
          ) : null
        }
      >
        <div className="space-y-4">
          {importing ? (
            <ImportForm
              orgId={orgId}
              onImported={() => {
                void qc.invalidateQueries({ queryKey: ["cable-tables", orgId] });
              }}
            />
          ) : null}
          {creating ? (
            <NewTableForm
              orgId={orgId}
              onCreated={(t) => {
                setCreating(false);
                setSelected(t.id);
                void qc.invalidateQueries({ queryKey: ["cable-tables", orgId] });
              }}
            />
          ) : null}
          <div className="flex flex-wrap items-end gap-4">
            <SelectField
              label="Country"
              value={country}
              onChange={(v) => {
                setCountry(v as "" | "IN" | "US");
              }}
              options={[
                { value: "", label: "All" },
                { value: "IN", label: COUNTRY_LABELS.IN },
                { value: "US", label: COUNTRY_LABELS.US },
              ]}
            />
            <CheckboxField label="Show archived" checked={archived} onChange={setArchived} />
          </div>
          {tables.isPending ? (
            <p className="text-sm text-slate-600">Loading cable tables…</p>
          ) : tables.isError ? (
            <Alert tone="error">{errorText(tables.error)}</Alert>
          ) : tables.data.length === 0 ? (
            <p className="text-sm text-slate-600">No cable tables yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {tables.data.map((t) => (
                <li key={t.id}>
                  <button
                    type="button"
                    aria-current={t.id === selected ? "true" : undefined}
                    onClick={() => {
                      setSelected(t.id);
                    }}
                    className={`flex w-full flex-wrap items-center justify-between gap-2 px-2 py-2 text-left ${t.id === selected ? "bg-slate-100" : ""}`}
                  >
                    <span>
                      <span className="font-semibold">{t.name}</span>
                      <span className="ml-2 text-slate-500">
                        {t.country_code} · {MATERIAL_LABELS[t.conductor_material]} · {t.row_count}{" "}
                        size{t.row_count === 1 ? "" : "s"}
                        {t.archived ? " · archived" : ""}
                      </span>
                    </span>
                    <VerificationBadge status={t.verification_status} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
      {selected ? (
        <TableDetail key={selected} orgId={orgId} tableId={selected} onCopied={setSelected} />
      ) : null}
    </>
  );
}
