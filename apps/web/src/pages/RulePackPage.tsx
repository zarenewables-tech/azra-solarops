import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  PACK_STATUS_LABELS,
  packTone,
  rulesApi,
  type Pack,
  type Rule,
  type RuleInput,
  type RuleKey,
} from "../api/rules";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const CIRCUIT_KINDS = [
  { value: "dc_string", label: "DC string" },
  { value: "dc_feeder", label: "DC feeder" },
  { value: "bess_dc", label: "Battery DC" },
  { value: "ac_inverter_output", label: "AC inverter output" },
  { value: "ac_feeder", label: "AC feeder" },
  { value: "other", label: "Other" },
];

const isFactor = (key: RuleKey) => key !== "cable.voltage_drop_limit_pct";

function describeParameters(rule: Rule): string {
  const p = rule.parameters;
  if (isFactor(rule.rule_key)) return `Factor ${String(p.factor)}`;
  const kind = CIRCUIT_KINDS.find((k) => k.value === p.circuit_kind)?.label ?? "";
  return `${kind}: ${String(p.limit_pct)} %`;
}

/** One rule with one regression test case. The expected result is typed by the person,
 * independently of the value, so a typing mistake in either shows up as a failing test. */
function RuleForm({ pack, onDone }: { pack: Pack; onDone: () => void }) {
  const qc = useQueryClient();
  const catalogue = useQuery({ queryKey: ["rules", "catalogue"], queryFn: rulesApi.catalogue });
  const sources = useQuery({ queryKey: ["rules", "sources"], queryFn: rulesApi.sources });
  const [key, setKey] = useState<RuleKey>("pv.mppt_operating_current_factor");
  const [factor, setFactor] = useState("");
  const [kind, setKind] = useState("dc_string");
  const [limit, setLimit] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [clause, setClause] = useState("");
  const [caseValue, setCaseValue] = useState("");
  const [expected, setExpected] = useState("");
  const [expectedWithin, setExpectedWithin] = useState("true");
  const factorRule = isFactor(key);
  const body = (): RuleInput => ({
    rule_key: key,
    parameters: factorRule ? { factor } : { circuit_kind: kind, limit_pct: limit },
    source_id: sourceId || null,
    source_clause_reference: clause,
    test_cases: [
      factorRule
        ? {
            name: `${caseValue} A`,
            input: { current_a: caseValue },
            expected: { design_current_a: expected },
          }
        : {
            name: `${caseValue} %`,
            input: { circuit_kind: kind, voltage_drop_pct: caseValue },
            expected: {
              applies: true,
              limit_pct: expected,
              within_limit: expectedWithin === "true",
            },
          },
    ],
  });
  const add = useMutation({
    mutationFn: () => rulesApi.addRule(pack.id, body()),
    onSuccess: (p) => {
      qc.setQueryData(["rules", "pack", pack.id], p);
      onDone();
    },
  });
  const relevantSources = (sources.data ?? []).filter(
    (s) => s.region === pack.country_code || s.region === "INTL",
  );
  return (
    <form
      className="grid gap-3 rounded-md border border-slate-200 p-4 sm:grid-cols-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate();
      }}
    >
      <SelectField
        className="sm:col-span-2"
        label="Rule"
        value={key}
        onChange={(v) => {
          setKey(v as RuleKey);
        }}
        options={(catalogue.data ?? []).map((c) => ({ value: c.key, label: c.title }))}
      />
      <p className="text-xs text-slate-500 sm:col-span-2">
        {catalogue.data?.find((c) => c.key === key)?.description}
      </p>
      {factorRule ? (
        <TextField
          label="Factor (dimensionless)"
          inputMode="decimal"
          value={factor}
          onChange={(e) => {
            setFactor(e.target.value);
          }}
        />
      ) : (
        <>
          <SelectField
            label="Circuit kind"
            value={kind}
            onChange={setKind}
            options={CIRCUIT_KINDS}
          />
          <TextField
            label="Voltage-drop limit (%)"
            inputMode="decimal"
            value={limit}
            onChange={(e) => {
              setLimit(e.target.value);
            }}
          />
        </>
      )}
      <SelectField
        label="Source"
        value={sourceId}
        onChange={setSourceId}
        options={[
          { value: "", label: "Choose a source" },
          ...relevantSources.map((s) => ({
            value: s.id,
            label: `${s.label}${s.status === "verified" ? "" : " (not yet checked)"}`,
          })),
        ]}
      />
      <TextField
        label="Clause or table, exactly as printed"
        value={clause}
        onChange={(e) => {
          setClause(e.target.value);
        }}
      />
      <fieldset className="grid gap-3 sm:col-span-2 sm:grid-cols-3">
        <legend className="mb-1 text-sm font-medium text-slate-700">
          Test case (work out the expected answer by hand)
        </legend>
        <TextField
          label={factorRule ? "Test current (A)" : "Test voltage drop (%)"}
          inputMode="decimal"
          value={caseValue}
          onChange={(e) => {
            setCaseValue(e.target.value);
          }}
        />
        <TextField
          label={factorRule ? "Expected design current (A)" : "Expected limit (%)"}
          inputMode="decimal"
          value={expected}
          onChange={(e) => {
            setExpected(e.target.value);
          }}
        />
        {factorRule ? null : (
          <SelectField
            label="Expected result"
            value={expectedWithin}
            onChange={setExpectedWithin}
            options={[
              { value: "true", label: "Within the limit" },
              { value: "false", label: "Over the limit" },
            ]}
          />
        )}
      </fieldset>
      {add.isError ? (
        <div className="sm:col-span-2">
          <Alert tone="error">{errorText(add.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" busy={add.isPending}>
          Add rule
        </Button>
        <Button variant="secondary" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function NoteAction({
  label,
  noteLabel,
  variant = "primary",
  run,
}: {
  label: string;
  noteLabel: string;
  variant?: "primary" | "secondary" | "danger";
  run: (note: string) => Promise<Pack>;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const action = useMutation({
    mutationFn: () => run(note),
    onSuccess: async (p) => {
      qc.setQueryData(["rules", "pack", p.id], p);
      await qc.invalidateQueries({ queryKey: ["rules", "packs"] });
      setOpen(false);
      setNote("");
    },
  });
  if (!open) {
    return (
      <Button
        variant={variant}
        onClick={() => {
          setOpen(true);
        }}
      >
        {label}
      </Button>
    );
  }
  return (
    <form
      className="w-full space-y-2 rounded-md border border-slate-200 p-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        action.mutate();
      }}
    >
      <TextField
        label={noteLabel}
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
        }}
      />
      {action.isError ? <Alert tone="error">{errorText(action.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" variant={variant} busy={action.isPending} disabled={!note.trim()}>
          {label}
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setOpen(false);
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

function DraftDates({ pack }: { pack: Pack }) {
  const qc = useQueryClient();
  const [from, setFrom] = useState(pack.effective_from ?? "");
  const [to, setTo] = useState(pack.effective_to ?? "");
  const save = useMutation({
    mutationFn: () =>
      rulesApi.updatePack(pack.id, { effective_from: from || null, effective_to: to || null }),
    onSuccess: (p) => {
      qc.setQueryData(["rules", "pack", p.id], p);
    },
  });
  return (
    <form
      className="grid items-end gap-3 sm:grid-cols-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <TextField
        label="Effective from"
        type="date"
        value={from}
        onChange={(e) => {
          setFrom(e.target.value);
        }}
      />
      <TextField
        label="Effective to (optional)"
        type="date"
        value={to}
        onChange={(e) => {
          setTo(e.target.value);
        }}
      />
      <Button type="submit" variant="secondary" busy={save.isPending}>
        Save dates
      </Button>
      {save.isError ? (
        <div className="sm:col-span-3">
          <Alert tone="error">{errorText(save.error)}</Alert>
        </div>
      ) : null}
    </form>
  );
}

function AdminActions({ pack }: { pack: Pack }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [version, setVersion] = useState("");
  const [summary, setSummary] = useState("");
  const submit = useMutation({
    mutationFn: () => rulesApi.submit(pack.id),
    onSuccess: (p) => {
      qc.setQueryData(["rules", "pack", p.id], p);
    },
  });
  const remove = useMutation({
    mutationFn: () => rulesApi.deletePack(pack.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["rules", "packs"] });
      void navigate("/rules");
    },
  });
  const copy = useMutation({
    mutationFn: () => rulesApi.newVersion(pack.id, version, summary),
    onSuccess: (p) => {
      void navigate(`/rules/packs/${p.id}`);
    },
  });
  const ownSubmission = pack.submitted_by?.id === me?.user.id;
  return (
    <div className="space-y-3">
      {pack.status === "draft" ? (
        <div className="flex flex-wrap gap-2">
          <Button
            busy={submit.isPending}
            disabled={pack.publish_problems.length > 0}
            onClick={() => {
              submit.mutate();
            }}
          >
            Submit for review
          </Button>
          <Button
            variant="danger"
            busy={remove.isPending}
            onClick={() => {
              remove.mutate();
            }}
          >
            Delete draft
          </Button>
        </div>
      ) : null}
      {submit.isError ? <Alert tone="error">{errorText(submit.error)}</Alert> : null}
      {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
      {pack.status === "in_review" ? (
        <>
          {ownSubmission ? (
            <Alert tone="info">
              You submitted this pack, so a different platform administrator must review and approve
              it.
            </Alert>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {ownSubmission ? null : (
              <NoteAction
                label="Approve and publish"
                noteLabel="Review note (what you checked)"
                run={(note) => rulesApi.approve(pack.id, note)}
              />
            )}
            <NoteAction
              label="Return to draft"
              noteLabel="What needs to change"
              variant="secondary"
              run={(note) => rulesApi.reject(pack.id, note)}
            />
          </div>
        </>
      ) : null}
      {pack.status === "published" ? (
        <NoteAction
          label="Retire this pack"
          noteLabel="Reason (projects using it must choose another pack)"
          variant="danger"
          run={(note) => rulesApi.retire(pack.id, note)}
        />
      ) : null}
      {pack.status === "published" || pack.status === "retired" ? (
        <form
          className="grid items-end gap-3 sm:grid-cols-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            copy.mutate();
          }}
        >
          <TextField
            label="New version"
            value={version}
            onChange={(e) => {
              setVersion(e.target.value);
            }}
          />
          <TextField
            label="What changes and why"
            value={summary}
            onChange={(e) => {
              setSummary(e.target.value);
            }}
          />
          <Button
            type="submit"
            variant="secondary"
            busy={copy.isPending}
            disabled={!version || !summary}
          >
            Start new version
          </Button>
          {copy.isError ? (
            <div className="sm:col-span-3">
              <Alert tone="error">{errorText(copy.error)}</Alert>
            </div>
          ) : null}
        </form>
      ) : null}
    </div>
  );
}

function RuleRow({ pack, rule, editable }: { pack: Pack; rule: Rule; editable: boolean }) {
  const qc = useQueryClient();
  const remove = useMutation({
    mutationFn: () => rulesApi.deleteRule(pack.id, rule.id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["rules", "pack", pack.id] });
    },
  });
  const passed = rule.test_results.filter((r) => r.passed).length;
  return (
    <li className="space-y-1 py-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">{rule.title}</span>
        <span className="font-mono">{describeParameters(rule)}</span>
      </div>
      {rule.frozen_source ? (
        <p className="text-slate-700">As approved: {rule.frozen_source}</p>
      ) : null}
      <p className="text-slate-700">
        {rule.frozen_source ? "Register entry now: " : ""}
        {rule.source ? rule.source.label : "No source linked"}
        {rule.source_clause_reference ? ` — ${rule.source_clause_reference}` : ""}
        {rule.source && rule.source.status !== "verified" ? (
          <>
            {" "}
            <Badge tone="warning">source not yet checked</Badge>
          </>
        ) : null}
      </p>
      <p className={passed === rule.test_results.length && passed > 0 ? "" : "text-red-800"}>
        Tests: {passed} of {rule.test_results.length} passed
        {rule.test_results
          .filter((r) => !r.passed)
          .map((r) => ` · “${r.name}”: ${r.error ?? `got ${JSON.stringify(r.actual)}`}`)
          .join("")}
      </p>
      {editable ? (
        <Button
          variant="secondary"
          busy={remove.isPending}
          onClick={() => {
            remove.mutate();
          }}
        >
          Remove rule
        </Button>
      ) : null}
      {remove.isError ? <Alert tone="error">{errorText(remove.error)}</Alert> : null}
    </li>
  );
}

export function RulePackPage() {
  const { packId = "" } = useParams();
  const { me } = useAuth();
  const isAdmin = me?.user.is_platform_admin ?? false;
  const [adding, setAdding] = useState(false);
  const pack = useQuery({
    queryKey: ["rules", "pack", packId],
    queryFn: () => rulesApi.pack(packId),
    enabled: Boolean(packId),
  });
  if (pack.isPending) return <p className="text-slate-600">Loading rule pack…</p>;
  if (pack.isError) return <Alert tone="error">{errorText(pack.error)}</Alert>;
  const p = pack.data;
  const editable = isAdmin && p.status === "draft";
  return (
    <>
      <div>
        <p className="text-sm text-slate-500">
          <Link to="/rules" className="underline">
            Standards &amp; rules
          </Link>{" "}
          / {p.pack_key}
        </p>
        <h1 className="text-2xl font-semibold">{p.label}</h1>
        <div className="mt-2 flex flex-wrap gap-2">
          <Badge tone={packTone(p.status)}>{PACK_STATUS_LABELS[p.status]}</Badge>
          <Badge>{p.country_code === "IN" ? "India" : "United States"}</Badge>
          <Badge>
            {p.jurisdiction_level}
            {p.jurisdiction_key ? ` · ${p.jurisdiction_key}` : ""}
          </Badge>
        </div>
      </div>

      {p.status === "published" ? (
        <Alert tone="success">
          Published {p.approved_at ? new Date(p.approved_at).toLocaleDateString() : ""} after review
          by {p.approved_by?.full_name ?? "—"}. Checks that use these values are calculation checks,
          not approvals. Content fingerprint {p.content_sha256?.slice(0, 16)}.
        </Alert>
      ) : null}
      {p.status === "retired" ? (
        <Alert tone="warning">
          Retired. Earlier calculation runs keep the values they used; new runs cannot use this
          pack.
        </Alert>
      ) : null}
      {p.publish_problems.length ? (
        <Alert tone="warning">
          <p className="font-medium">Not ready to publish:</p>
          <ul className="ml-4 list-disc">
            {p.publish_problems.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </Alert>
      ) : p.status === "draft" ? (
        <Alert tone="info">All checks pass. Submit it for a second administrator to review.</Alert>
      ) : null}
      {p.review_note && p.status === "draft" ? (
        <Alert tone="warning">Returned by the reviewer: “{p.review_note}”</Alert>
      ) : null}

      <Card title="Details">
        <dl className="grid gap-3 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-slate-500">Effective</dt>
            <dd>
              {p.effective_from ?? "not set"}
              {p.effective_to ? ` to ${p.effective_to}` : ""}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">Scope</dt>
            <dd>{p.scope || "—"}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Created by</dt>
            <dd>{p.created_by?.full_name ?? "—"}</dd>
          </div>
          <div className="sm:col-span-3">
            <dt className="text-slate-500">Change summary</dt>
            <dd className="whitespace-pre-line">{p.change_summary || "—"}</dd>
          </div>
        </dl>
        {editable ? (
          <div className="mt-4">
            <DraftDates pack={p} />
          </div>
        ) : null}
      </Card>

      <Card
        title={`Rules (${String(p.rules.length)})`}
        actions={
          editable && !adding ? (
            <Button
              onClick={() => {
                setAdding(true);
              }}
            >
              Add rule
            </Button>
          ) : null
        }
      >
        {adding ? (
          <RuleForm
            pack={p}
            onDone={() => {
              setAdding(false);
            }}
          />
        ) : null}
        {p.rules.length === 0 ? <p className="text-sm text-slate-600">No rules yet.</p> : null}
        <ul className="divide-y divide-slate-100">
          {p.rules.map((r) => (
            <RuleRow key={r.id} pack={p} rule={r} editable={editable} />
          ))}
        </ul>
      </Card>

      {isAdmin ? (
        <Card title="Review and release">
          <AdminActions pack={p} />
        </Card>
      ) : null}
    </>
  );
}
