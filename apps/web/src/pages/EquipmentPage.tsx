import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type SyntheticEvent } from "react";

import {
  equipmentApi,
  type EquipmentModel,
  type EquipmentType,
  type ModelSummary,
  type Specifications,
  type VerificationStatus,
} from "../api/equipment";
import { EQUIPMENT_TYPE_LABELS, formatValue, SPEC_FIELDS, specLabel } from "../api/equipmentLabels";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";

const TYPE_OPTIONS = (Object.keys(EQUIPMENT_TYPE_LABELS) as EquipmentType[]).map((t) => ({
  value: t,
  label: EQUIPMENT_TYPE_LABELS[t],
}));

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  if (status === "verified") return <Badge tone="success">Verified by engineer</Badge>;
  if (status === "rejected") return <Badge tone="danger">Rejected</Badge>;
  return <Badge tone="warning">Unverified — engineer review required</Badge>;
}

// ---- specification entry ------------------------------------------------------------------

interface Parameter {
  name: string;
  value: string;
  unit: string;
}

type SpecDraft = Record<string, string>;

function draftFromSpecs(specs: Specifications): { values: SpecDraft; params: Parameter[] } {
  const values: SpecDraft = {};
  let params: Parameter[] = [];
  for (const [k, v] of Object.entries(specs)) {
    if (k === "parameters" && Array.isArray(v)) params = v as Parameter[];
    else if (v !== null && v !== undefined) values[k] = formatValue(v);
  }
  return { values, params };
}

/** Build the request body. Empty fields are left out so the server reports them as missing. */
function specsFromDraft(type: EquipmentType, values: SpecDraft, params: Parameter[]) {
  const fields = SPEC_FIELDS[type];
  if (!fields) {
    return {
      parameters: params
        .filter((p) => p.name.trim() || p.value.trim())
        .map((p) => ({ name: p.name, value: p.value, unit: p.unit })),
    };
  }
  const out: Specifications = {};
  for (const f of fields) {
    const raw = values[f.key]?.trim();
    if (!raw) continue;
    out[f.key] = f.kind === "phases" ? Number(raw) : raw;
  }
  return out;
}

function SpecInputs({
  type,
  values,
  params,
  onValues,
  onParams,
}: {
  type: EquipmentType;
  values: SpecDraft;
  params: Parameter[];
  onValues: (v: SpecDraft) => void;
  onParams: (p: Parameter[]) => void;
}) {
  const fields = SPEC_FIELDS[type];
  if (!fields) {
    return (
      <fieldset className="space-y-3">
        <legend className="text-sm font-semibold text-slate-800">
          Ratings from the datasheet (name, value, unit)
        </legend>
        {params.length === 0 ? (
          <p className="text-sm text-slate-600">No ratings entered yet.</p>
        ) : null}
        {params.map((p, i) => (
          <div key={i} className="grid items-end gap-2 sm:grid-cols-[2fr_1fr_1fr_auto]">
            <TextField
              label={`Rating ${String(i + 1)} name`}
              value={p.name}
              onChange={(e) => {
                onParams(params.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)));
              }}
            />
            <TextField
              label="Value"
              value={p.value}
              onChange={(e) => {
                onParams(params.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)));
              }}
            />
            <TextField
              label="Unit"
              value={p.unit}
              onChange={(e) => {
                onParams(params.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)));
              }}
            />
            <Button
              variant="secondary"
              onClick={() => {
                onParams(params.filter((_, j) => j !== i));
              }}
            >
              Remove
            </Button>
          </div>
        ))}
        <Button
          variant="secondary"
          onClick={() => {
            onParams([...params, { name: "", value: "", unit: "" }]);
          }}
        >
          Add rating
        </Button>
      </fieldset>
    );
  }
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-semibold text-slate-800">
        Ratings from the datasheet
      </legend>
      <p className="mb-3 text-xs text-slate-600">
        Copy values exactly as printed on the manufacturer datasheet. Leave a field empty if it is
        not on the datasheet; it will be flagged as missing rather than assumed.
      </p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {fields.map((f) =>
          f.kind === "phases" ? (
            <SelectField
              key={f.key}
              label={f.label}
              value={values[f.key] ?? ""}
              onChange={(v) => {
                onValues({ ...values, [f.key]: v });
              }}
              options={[
                { value: "", label: "Not entered" },
                { value: "1", label: "Single phase" },
                { value: "3", label: "Three phase" },
              ]}
            />
          ) : (
            <TextField
              key={f.key}
              label={f.unit ? `${f.label} (${f.unit})` : f.label}
              inputMode={f.kind === "text" ? "text" : "decimal"}
              value={values[f.key] ?? ""}
              onChange={(e) => {
                onValues({ ...values, [f.key]: e.target.value });
              }}
            />
          ),
        )}
      </div>
    </fieldset>
  );
}

// ---- new model ----------------------------------------------------------------------------

function NewModelForm({ orgId, onDone }: { orgId: string; onDone: (id?: string) => void }) {
  const qc = useQueryClient();
  const manufacturers = useQuery({
    queryKey: ["manufacturers", orgId],
    queryFn: () => equipmentApi.manufacturers(orgId),
  });
  const [manufacturerId, setManufacturerId] = useState("");
  const [newManufacturer, setNewManufacturer] = useState("");
  const [type, setType] = useState<EquipmentType>("module");
  const [modelNumber, setModelNumber] = useState("");
  const [revision, setRevision] = useState("");
  const [values, setValues] = useState<SpecDraft>({});
  const [params, setParams] = useState<Parameter[]>([]);

  const create = useMutation({
    mutationFn: async () => {
      let mid = manufacturerId;
      if (mid === "__new__") {
        const m = await equipmentApi.createManufacturer(orgId, { name: newManufacturer });
        mid = m.id;
      }
      return equipmentApi.createModel(orgId, {
        manufacturer_id: mid,
        equipment_type: type,
        model_number: modelNumber,
        datasheet_revision: revision,
        specifications: specsFromDraft(type, values, params),
      });
    },
    onSuccess: async (model) => {
      await qc.invalidateQueries({ queryKey: ["manufacturers", orgId] });
      await qc.invalidateQueries({ queryKey: ["equipment-models", orgId] });
      onDone(model.id);
    },
  });

  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    create.mutate();
  };
  const manufacturerReady =
    (manufacturerId && manufacturerId !== "__new__") ||
    (manufacturerId === "__new__" && newManufacturer.trim());

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {create.isError ? <Alert tone="error">{errorText(create.error)}</Alert> : null}
      {manufacturers.isError ? <Alert tone="error">{errorText(manufacturers.error)}</Alert> : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Manufacturer"
          value={manufacturerId}
          onChange={setManufacturerId}
          disabled={manufacturers.isPending}
          options={[
            { value: "", label: manufacturers.isPending ? "Loading…" : "Choose a manufacturer" },
            ...(manufacturers.data ?? []).map((m) => ({ value: m.id, label: m.name })),
            { value: "__new__", label: "+ Add a new manufacturer" },
          ]}
        />
        {manufacturerId === "__new__" ? (
          <TextField
            label="New manufacturer name"
            value={newManufacturer}
            onChange={(e) => {
              setNewManufacturer(e.target.value);
            }}
          />
        ) : (
          <span />
        )}
        <SelectField
          label="Equipment type"
          value={type}
          onChange={(v) => {
            setType(v as EquipmentType);
            setValues({});
            setParams([]);
          }}
          options={TYPE_OPTIONS}
        />
        <TextField
          label="Model number"
          value={modelNumber}
          onChange={(e) => {
            setModelNumber(e.target.value);
          }}
        />
        <TextField
          label="Datasheet revision"
          hint="As printed on the datasheet, for example 'Rev 2.1 / 2026-03'."
          value={revision}
          onChange={(e) => {
            setRevision(e.target.value);
          }}
        />
      </div>
      <SpecInputs
        type={type}
        values={values}
        params={params}
        onValues={setValues}
        onParams={setParams}
      />
      <Alert tone="info">
        New entries start as unverified. Upload the datasheet next, then an authorised engineer
        verifies the values before they can be relied on.
      </Alert>
      <div className="flex gap-2">
        <Button
          type="submit"
          busy={create.isPending}
          disabled={!manufacturerReady || !modelNumber.trim()}
        >
          Save equipment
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

// ---- model detail -------------------------------------------------------------------------

function FilePicker({
  label,
  busy,
  onPick,
  buttonText,
}: {
  label: string;
  busy: boolean;
  onPick: (file: File) => void;
  buttonText: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div>
        <label className="block text-sm font-medium text-slate-700">
          {label}
          <input
            ref={input}
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff"
            className="mt-1 block text-sm"
            onChange={(e) => {
              setName(e.target.files?.[0]?.name ?? "");
            }}
          />
        </label>
      </div>
      <Button
        variant="secondary"
        busy={busy}
        disabled={!name}
        onClick={() => {
          const file = input.current?.files?.[0];
          if (file) onPick(file);
        }}
      >
        {buttonText}
      </Button>
    </div>
  );
}

function SpecTable({ model }: { model: EquipmentModel }) {
  const fields = SPEC_FIELDS[model.equipment_type];
  const params = model.specifications.parameters;
  if (!fields) {
    const list = Array.isArray(params) ? (params as Parameter[]) : [];
    if (list.length === 0) return <p className="text-sm text-slate-600">No ratings entered.</p>;
    return (
      <table className="w-full text-sm">
        <tbody>
          {list.map((p, i) => (
            <tr key={i} className="border-b border-slate-100">
              <th scope="row" className="py-1 pr-4 text-left font-normal text-slate-600">
                {p.name}
              </th>
              <td className="py-1">
                {p.value} {p.unit}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return (
    <table className="w-full text-sm">
      <tbody>
        {fields.map((f) => {
          const v = model.specifications[f.key];
          return (
            <tr key={f.key} className="border-b border-slate-100">
              <th scope="row" className="py-1 pr-4 text-left font-normal text-slate-600">
                {specLabel(model.equipment_type, f.key)}
              </th>
              <td className="py-1">
                {v === undefined || v === null ? (
                  <span className="text-slate-400">Not entered</span>
                ) : (
                  formatValue(v)
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ModelDetail({ orgId, modelId }: { orgId: string; modelId: string }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const canManage = can("equipment.manage");
  const canVerify = can("equipment.verify");
  const detail = useQuery({
    queryKey: ["equipment-model", orgId, modelId],
    queryFn: () => equipmentApi.model(orgId, modelId),
  });
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<SpecDraft>({});
  const [params, setParams] = useState<Parameter[]>([]);
  const [dsRevision, setDsRevision] = useState("");
  const [verifyNote, setVerifyNote] = useState("");
  const [cert, setCert] = useState({ scheme: "", number: "", issuer: "", from: "", to: "" });

  const apply = async (model: EquipmentModel) => {
    qc.setQueryData(["equipment-model", orgId, modelId], model);
    await qc.invalidateQueries({ queryKey: ["equipment-models", orgId] });
  };
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => equipmentApi.updateModel(orgId, modelId, body),
    onSuccess: async (m) => {
      setEditing(false);
      await apply(m);
    },
  });
  const upload = useMutation({
    mutationFn: (file: File) => equipmentApi.uploadDatasheet(orgId, modelId, file, dsRevision),
    onSuccess: apply,
  });
  const verify = useMutation({
    mutationFn: (decision: "verified" | "rejected") =>
      equipmentApi.verify(orgId, modelId, decision, verifyNote),
    onSuccess: async (m) => {
      setVerifyNote("");
      await apply(m);
    },
  });
  const addCert = useMutation({
    mutationFn: () =>
      equipmentApi.addCertification(orgId, modelId, {
        scheme_or_standard: cert.scheme,
        certificate_number: cert.number || null,
        issuer: cert.issuer || null,
        valid_from: cert.from || null,
        valid_to: cert.to || null,
      }),
    onSuccess: async (m) => {
      setCert({ scheme: "", number: "", issuer: "", from: "", to: "" });
      await apply(m);
    },
  });
  const evidence = useMutation({
    mutationFn: ({ certId, file }: { certId: string; file: File }) =>
      equipmentApi.uploadEvidence(orgId, modelId, certId, file),
    onSuccess: apply,
  });
  const review = useMutation({
    mutationFn: ({ certId, decision }: { certId: string; decision: "verified" | "rejected" }) =>
      equipmentApi.reviewCertification(orgId, modelId, certId, decision),
    onSuccess: apply,
  });

  if (detail.isPending) return <p className="text-sm text-slate-600">Loading equipment…</p>;
  if (detail.isError) return <Alert tone="error">{errorText(detail.error)}</Alert>;
  const m = detail.data;

  return (
    <div className="space-y-5 rounded-lg border border-slate-200 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <VerificationBadge status={m.verification_status} />
        {m.archived ? <Badge>Archived</Badge> : null}
        <span className="text-xs text-slate-500">
          Datasheet revision: {m.datasheet_revision || "not recorded"}
        </span>
      </div>
      {m.verification_status === "verified" && m.verified_by ? (
        <p className="text-xs text-slate-600">
          Verified by {m.verified_by.full_name}
          {m.verified_at ? ` on ${new Date(m.verified_at).toLocaleDateString()}` : ""}
          {m.verification_note ? ` — ${m.verification_note}` : ""}
        </p>
      ) : null}
      {m.verification_status === "rejected" && m.verification_note ? (
        <Alert tone="error">Rejected: {m.verification_note}</Alert>
      ) : null}
      {m.missing_fields.length > 0 ? (
        <Alert tone="warning">
          Engineer review required: these ratings are needed by later calculations and are not
          entered yet: {m.missing_fields.map((k) => specLabel(m.equipment_type, k)).join(", ")}.
        </Alert>
      ) : null}

      <section aria-labelledby={`specs-${m.id}`}>
        <div className="mb-2 flex items-center justify-between">
          <h3 id={`specs-${m.id}`} className="text-sm font-semibold">
            Ratings
          </h3>
          {canManage && !editing ? (
            <Button
              variant="secondary"
              onClick={() => {
                const d = draftFromSpecs(m.specifications);
                setValues(d.values);
                setParams(d.params);
                setEditing(true);
              }}
            >
              Edit ratings
            </Button>
          ) : null}
        </div>
        {editing ? (
          <div className="space-y-3">
            <SpecInputs
              type={m.equipment_type}
              values={values}
              params={params}
              onValues={setValues}
              onParams={setParams}
            />
            <Alert tone="warning">
              Saving changed ratings sends this entry back to unverified. Projects that already use
              it keep their own copy and are not changed.
            </Alert>
            <div className="flex gap-2">
              <Button
                busy={save.isPending}
                onClick={() => {
                  save.mutate({
                    specifications: specsFromDraft(m.equipment_type, values, params),
                  });
                }}
              >
                Save ratings
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  setEditing(false);
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <SpecTable model={m} />
        )}
        {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
      </section>

      <section aria-labelledby={`ds-${m.id}`} className="space-y-2">
        <h3 id={`ds-${m.id}`} className="text-sm font-semibold">
          Datasheet
        </h3>
        {m.datasheet_file_id ? (
          <a
            className="text-sm underline"
            href={equipmentApi.downloadUrl(orgId, m.datasheet_file_id)}
          >
            Download {m.datasheet_filename ?? "datasheet"}
          </a>
        ) : (
          <p className="text-sm text-slate-600">
            No datasheet uploaded. It is required before an engineer can verify this entry.
          </p>
        )}
        {canManage ? (
          <div className="flex flex-wrap items-end gap-3">
            <TextField
              label="Datasheet revision (optional)"
              value={dsRevision}
              onChange={(e) => {
                setDsRevision(e.target.value);
              }}
            />
            <FilePicker
              label={m.datasheet_file_id ? "Replace datasheet" : "Upload datasheet"}
              buttonText="Upload"
              busy={upload.isPending}
              onPick={(file) => {
                upload.mutate(file);
              }}
            />
          </div>
        ) : null}
        {upload.isError ? <Alert tone="error">{errorText(upload.error)}</Alert> : null}
      </section>

      {canVerify ? (
        <section aria-labelledby={`verify-${m.id}`} className="space-y-2">
          <h3 id={`verify-${m.id}`} className="text-sm font-semibold">
            Engineer verification
          </h3>
          <p className="text-xs text-slate-600">
            Verify only after checking every entered rating against the uploaded datasheet.
          </p>
          <TextField
            label="Verification note"
            value={verifyNote}
            onChange={(e) => {
              setVerifyNote(e.target.value);
            }}
          />
          <div className="flex gap-2">
            <Button
              busy={verify.isPending && verify.variables === "verified"}
              disabled={!m.datasheet_file_id}
              onClick={() => {
                verify.mutate("verified");
              }}
            >
              Mark as verified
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
        </section>
      ) : null}

      <section aria-labelledby={`certs-${m.id}`} className="space-y-3">
        <h3 id={`certs-${m.id}`} className="text-sm font-semibold">
          Certifications
        </h3>
        <p className="text-xs text-slate-600">
          A certification is only shown as verified after an engineer checks the uploaded
          certificate. Nothing here is looked up or assumed automatically.
        </p>
        {m.certifications.length === 0 ? (
          <p className="text-sm text-slate-600">No certifications recorded.</p>
        ) : (
          <ul className="divide-y divide-slate-100 text-sm">
            {m.certifications.map((c) => (
              <li key={c.id} className="space-y-2 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{c.scheme_or_standard}</span>
                  {c.certificate_number ? <span>No. {c.certificate_number}</span> : null}
                  {c.issuer ? <span className="text-slate-500">{c.issuer}</span> : null}
                  <VerificationBadge status={c.status} />
                  {c.expired ? <Badge tone="danger">Expired</Badge> : null}
                  {c.valid_to ? (
                    <span className="text-xs text-slate-500">valid to {c.valid_to}</span>
                  ) : null}
                </div>
                {c.evidence_file_id ? (
                  <a
                    className="underline"
                    href={equipmentApi.downloadUrl(orgId, c.evidence_file_id)}
                  >
                    Download {c.evidence_filename ?? "certificate"}
                  </a>
                ) : (
                  <p className="text-xs text-slate-500">No certificate uploaded yet.</p>
                )}
                <div className="flex flex-wrap items-end gap-3">
                  {canManage ? (
                    <FilePicker
                      label="Certificate file"
                      buttonText="Upload certificate"
                      busy={evidence.isPending && evidence.variables.certId === c.id}
                      onPick={(file) => {
                        evidence.mutate({ certId: c.id, file });
                      }}
                    />
                  ) : null}
                  {canVerify && c.evidence_file_id ? (
                    <>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          review.mutate({ certId: c.id, decision: "verified" });
                        }}
                      >
                        Verify certificate
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          review.mutate({ certId: c.id, decision: "rejected" });
                        }}
                      >
                        Reject certificate
                      </Button>
                    </>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
        {evidence.isError ? <Alert tone="error">{errorText(evidence.error)}</Alert> : null}
        {review.isError ? <Alert tone="error">{errorText(review.error)}</Alert> : null}
        {canManage ? (
          <form
            className="grid items-end gap-3 sm:grid-cols-3"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              addCert.mutate();
            }}
          >
            <TextField
              label="Scheme or standard"
              hint="Exactly as written on the certificate."
              value={cert.scheme}
              onChange={(e) => {
                setCert({ ...cert, scheme: e.target.value });
              }}
            />
            <TextField
              label="Certificate number"
              value={cert.number}
              onChange={(e) => {
                setCert({ ...cert, number: e.target.value });
              }}
            />
            <TextField
              label="Issuer"
              value={cert.issuer}
              onChange={(e) => {
                setCert({ ...cert, issuer: e.target.value });
              }}
            />
            <TextField
              label="Valid from"
              type="date"
              value={cert.from}
              onChange={(e) => {
                setCert({ ...cert, from: e.target.value });
              }}
            />
            <TextField
              label="Valid to"
              type="date"
              value={cert.to}
              onChange={(e) => {
                setCert({ ...cert, to: e.target.value });
              }}
            />
            <Button type="submit" busy={addCert.isPending} disabled={!cert.scheme.trim()}>
              Add certification
            </Button>
            {addCert.isError ? (
              <div className="sm:col-span-3">
                <Alert tone="error">{errorText(addCert.error)}</Alert>
              </div>
            ) : null}
          </form>
        ) : null}
      </section>

      {canManage ? (
        <div>
          <Button
            variant="secondary"
            busy={save.isPending}
            onClick={() => {
              save.mutate({ archived: !m.archived });
            }}
          >
            {m.archived ? "Restore to catalogue" : "Archive (hide from new designs)"}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

// ---- page ---------------------------------------------------------------------------------

function ModelRow({
  model,
  open,
  onToggle,
  orgId,
}: {
  model: ModelSummary;
  open: boolean;
  onToggle: () => void;
  orgId: string;
}) {
  return (
    <li className="py-3">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full flex-wrap items-center justify-between gap-2 text-left"
      >
        <span>
          <span className="font-medium">
            {model.manufacturer.name} {model.model_number}
          </span>
          <span className="ml-2 text-sm text-slate-500">
            {EQUIPMENT_TYPE_LABELS[model.equipment_type]}
            {model.datasheet_revision ? ` · rev ${model.datasheet_revision}` : ""}
          </span>
        </span>
        <span className="flex flex-wrap items-center gap-2">
          {!model.has_datasheet ? <Badge tone="warning">No datasheet</Badge> : null}
          {model.missing_fields.length > 0 ? (
            <Badge tone="warning">{model.missing_fields.length} ratings missing</Badge>
          ) : null}
          {model.archived ? <Badge>Archived</Badge> : null}
          <VerificationBadge status={model.verification_status} />
        </span>
      </button>
      {open ? (
        <div className="mt-3">
          <ModelDetail orgId={orgId} modelId={model.id} />
        </div>
      ) : null}
    </li>
  );
}

export function EquipmentPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [type, setType] = useState<EquipmentType | "">("");
  const [status, setStatus] = useState<VerificationStatus | "">("");
  const [q, setQ] = useState("");
  const [archived, setArchived] = useState(false);
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const models = useQuery({
    queryKey: ["equipment-models", orgId, type, status, q, archived],
    queryFn: () =>
      equipmentApi.models(orgId, {
        equipment_type: type,
        verification_status: status,
        q,
        include_archived: archived,
      }),
    enabled: Boolean(orgId),
  });

  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold">Equipment library</h1>
        <p className="mt-1 text-sm text-slate-600">
          Your organisation&apos;s catalogue of modules, inverters, batteries and other equipment.
          Ratings come from uploaded datasheets and must be verified by an engineer.
        </p>
      </div>
      <Card
        title={adding ? "New equipment" : undefined}
        actions={
          !adding && can("equipment.manage") ? (
            <Button
              onClick={() => {
                setAdding(true);
              }}
            >
              Add equipment
            </Button>
          ) : null
        }
      >
        {adding ? (
          <NewModelForm
            orgId={orgId}
            onDone={(id) => {
              setAdding(false);
              if (id) setOpenId(id);
            }}
          />
        ) : (
          <div className="flex flex-wrap items-end gap-4">
            <TextField
              label="Search"
              type="search"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
              }}
              className="w-64"
            />
            <SelectField
              label="Type"
              value={type}
              onChange={(v) => {
                setType(v as EquipmentType | "");
              }}
              options={[{ value: "", label: "All types" }, ...TYPE_OPTIONS]}
              className="w-56"
            />
            <SelectField
              label="Verification"
              value={status}
              onChange={(v) => {
                setStatus(v as VerificationStatus | "");
              }}
              options={[
                { value: "", label: "Any" },
                { value: "unverified", label: "Unverified" },
                { value: "verified", label: "Verified" },
                { value: "rejected", label: "Rejected" },
              ]}
              className="w-44"
            />
            <CheckboxField label="Show archived" checked={archived} onChange={setArchived} />
          </div>
        )}
      </Card>
      <Card>
        {models.isPending ? (
          <p className="text-sm text-slate-600">Loading equipment…</p>
        ) : models.isError ? (
          <Alert tone="error">{errorText(models.error)}</Alert>
        ) : models.data.length === 0 ? (
          <p className="text-sm text-slate-600">
            {q || type || status
              ? "No equipment matches these filters."
              : "No equipment yet. Add your first module or inverter from its datasheet."}
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {models.data.map((model) => (
              <ModelRow
                key={model.id}
                model={model}
                orgId={orgId}
                open={openId === model.id}
                onToggle={() => {
                  setOpenId(openId === model.id ? null : model.id);
                }}
              />
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
