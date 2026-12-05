import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import {
  PACK_STATUS_LABELS,
  PROFILE_STATUS_LABELS,
  packTone,
  profileTone,
  SOURCE_STATUS_LABELS,
  rulesApi,
  type JurisdictionLevel,
  type SourceRegion,
  type SourceStatus,
  type StandardsSource,
} from "../api/rules";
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
import { NewProfileForm } from "./JurisdictionProfilePage";

const sourceTone = (s: SourceStatus) =>
  s === "verified" ? "success" : s === "superseded" ? "neutral" : "warning";

const LEVELS: { value: JurisdictionLevel; label: string }[] = [
  { value: "national", label: "National" },
  { value: "state", label: "State / UT" },
  { value: "utility", label: "Utility / DISCOM" },
  { value: "local", label: "Local (AHJ, county, city)" },
];

function NewPackForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    pack_key: "",
    name: "",
    version: "1",
    country_code: "IN" as "IN" | "US",
    jurisdiction_level: "national" as JurisdictionLevel,
    jurisdiction_key: "",
    scope: "",
    effective_from: "",
    change_summary: "",
  });
  const set = (key: keyof typeof form) => (value: string) => {
    setForm((f) => ({ ...f, [key]: value }));
  };
  const create = useMutation({
    mutationFn: () => rulesApi.createPack({ ...form, effective_from: form.effective_from || null }),
    onSuccess: (pack) => {
      void navigate(`/rules/packs/${pack.id}`);
    },
  });
  return (
    <form
      className="grid gap-3 rounded-md border border-slate-200 p-4 sm:grid-cols-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <TextField
        label="Pack key"
        hint="Stays the same across versions, e.g. in-national-baseline (lower case, dashes)."
        value={form.pack_key}
        onChange={(e) => {
          set("pack_key")(e.target.value);
        }}
        required
      />
      <TextField
        label="Name"
        value={form.name}
        onChange={(e) => {
          set("name")(e.target.value);
        }}
        required
      />
      <TextField
        label="Version"
        value={form.version}
        onChange={(e) => {
          set("version")(e.target.value);
        }}
        required
      />
      <SelectField
        label="Country"
        value={form.country_code}
        onChange={set("country_code")}
        options={[
          { value: "IN", label: "India" },
          { value: "US", label: "United States" },
        ]}
      />
      <SelectField
        label="Jurisdiction level"
        value={form.jurisdiction_level}
        onChange={set("jurisdiction_level")}
        options={LEVELS}
      />
      <TextField
        label="Jurisdiction (state, DISCOM, AHJ…)"
        hint="Leave empty for a national pack."
        value={form.jurisdiction_key}
        onChange={(e) => {
          set("jurisdiction_key")(e.target.value);
        }}
      />
      <TextField
        label="Effective from"
        type="date"
        value={form.effective_from}
        onChange={(e) => {
          set("effective_from")(e.target.value);
        }}
      />
      <TextField
        label="Scope"
        hint="e.g. C&I rooftop PV"
        value={form.scope}
        onChange={(e) => {
          set("scope")(e.target.value);
        }}
      />
      <TextAreaField
        className="sm:col-span-2"
        label="Change summary"
        value={form.change_summary}
        onChange={(e) => {
          set("change_summary")(e.target.value);
        }}
      />
      {create.isError ? (
        <div className="sm:col-span-2">
          <Alert tone="error">{errorText(create.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" busy={create.isPending}>
          Create draft
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function SourceForm({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    region: "IN" as SourceRegion,
    publisher: "",
    document_title: "",
    document_id: "",
    edition: "",
    amendment: "",
    source_url: "",
    access_date: "",
    copyright_access_notes: "",
  });
  const set = (key: keyof typeof form) => (value: string) => {
    setForm((f) => ({ ...f, [key]: value }));
  };
  const create = useMutation({
    mutationFn: () =>
      rulesApi.createSource({
        ...form,
        source_url: form.source_url || null,
        access_date: form.access_date || null,
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["rules", "sources"] });
      onClose();
    },
  });
  const text = (key: keyof typeof form, label: string, hint?: string) => (
    <TextField
      label={label}
      hint={hint}
      value={form[key]}
      onChange={(e) => {
        set(key)(e.target.value);
      }}
    />
  );
  return (
    <form
      className="grid gap-3 rounded-md border border-slate-200 p-4 sm:grid-cols-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <SelectField
        label="Region"
        value={form.region}
        onChange={set("region")}
        options={[
          { value: "IN", label: "India" },
          { value: "US", label: "United States" },
          { value: "INTL", label: "International" },
        ]}
      />
      {text("publisher", "Publisher")}
      {text("document_id", "Document number", "Exactly as printed, e.g. the standard's number")}
      {text("document_title", "Document title")}
      {text("edition", "Edition", "The edition you hold, not the latest you have heard of")}
      {text("amendment", "Amendments")}
      {text("source_url", "Official link")}
      <TextField
        label="Access date"
        type="date"
        value={form.access_date}
        onChange={(e) => {
          set("access_date")(e.target.value);
        }}
      />
      <TextAreaField
        className="sm:col-span-2"
        label="Copyright / access notes"
        hint="Where the licensed copy is kept. Never paste the standard's text here."
        value={form.copyright_access_notes}
        onChange={(e) => {
          set("copyright_access_notes")(e.target.value);
        }}
      />
      {create.isError ? (
        <div className="sm:col-span-2">
          <Alert tone="error">{errorText(create.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" busy={create.isPending}>
          Add source
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function SourceStatusControl({ source }: { source: StandardsSource }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const [target, setTarget] = useState<SourceStatus | null>(null);
  const change = useMutation({
    mutationFn: (status: SourceStatus) => rulesApi.setSourceStatus(source.id, status, note),
    onSuccess: async () => {
      setTarget(null);
      setNote("");
      await qc.invalidateQueries({ queryKey: ["rules", "sources"] });
    },
  });
  const choices: { status: SourceStatus; label: string }[] =
    source.status === "registered"
      ? [
          { status: "verified", label: "Mark verified" },
          { status: "superseded", label: "Mark superseded" },
        ]
      : [{ status: "registered", label: "Reopen for edits" }];
  if (target === null) {
    return (
      <div className="flex flex-wrap gap-2">
        {choices.map((c) => (
          <Button
            key={c.status}
            variant="secondary"
            onClick={() => {
              setTarget(c.status);
            }}
          >
            {c.label}
          </Button>
        ))}
      </div>
    );
  }
  return (
    <form
      className="space-y-2"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        change.mutate(target);
      }}
    >
      <TextField
        label={
          target === "verified" ? "What you checked (edition, amendments, licensed copy)" : "Reason"
        }
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
        }}
        required
      />
      {change.isError ? <Alert tone="error">{errorText(change.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" busy={change.isPending} disabled={!note.trim()}>
          Confirm
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setTarget(null);
          }}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function RulesPage() {
  const { me } = useAuth();
  const isAdmin = me?.user.is_platform_admin ?? false;
  const [country, setCountry] = useState<"" | "IN" | "US">("");
  const [newPack, setNewPack] = useState(false);
  const [newSource, setNewSource] = useState(false);
  const packs = useQuery({
    queryKey: ["rules", "packs", country],
    queryFn: () => rulesApi.packs(country || undefined),
  });
  const sources = useQuery({ queryKey: ["rules", "sources"], queryFn: rulesApi.sources });
  const [newProfile, setNewProfile] = useState(false);
  const profiles = useQuery({
    queryKey: ["rules", "profiles", country],
    queryFn: () => rulesApi.profiles(country || undefined),
  });

  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold">Standards &amp; rules</h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">
          Rule packs hold the country and jurisdiction values that calculations use, such as design
          factors and voltage-drop limits. Every value cites a checked source and clause, passes its
          own tests, and is approved by a second administrator before anyone can use it. India and
          US packs are separate. A project uses exactly one published pack, chosen on its project
          page.
        </p>
      </div>
      {isAdmin ? null : (
        <Alert tone="info">
          You can read published packs and the source register. Only Azra platform administrators
          can add or approve rules.
        </Alert>
      )}

      <Card
        title="Rule packs"
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <SelectField
              label="Country"
              value={country}
              onChange={(v) => {
                setCountry(v as "" | "IN" | "US");
              }}
              options={[
                { value: "", label: "All" },
                { value: "IN", label: "India" },
                { value: "US", label: "United States" },
              ]}
            />
            {isAdmin && !newPack ? (
              <Button
                onClick={() => {
                  setNewPack(true);
                }}
              >
                New rule pack
              </Button>
            ) : null}
          </div>
        }
      >
        {newPack ? (
          <NewPackForm
            onClose={() => {
              setNewPack(false);
            }}
          />
        ) : null}
        {packs.isPending ? <p className="text-sm text-slate-600">Loading rule packs…</p> : null}
        {packs.isError ? <Alert tone="error">{errorText(packs.error)}</Alert> : null}
        {packs.data?.length === 0 ? (
          <p className="text-sm text-slate-600">
            No rule packs {isAdmin ? "yet" : "have been published yet"}. Until one is published and
            selected on a project, checks that need jurisdiction values stay NOT CHECKED.
          </p>
        ) : null}
        {packs.data?.length ? (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Pack</th>
                  <th className="py-2 pr-4 font-medium">Country</th>
                  <th className="py-2 pr-4 font-medium">Jurisdiction</th>
                  <th className="py-2 pr-4 font-medium">Effective</th>
                  <th className="py-2 pr-4 font-medium">Rules</th>
                  <th className="py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {packs.data.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2 pr-4">
                      <Link to={`/rules/packs/${p.id}`} className="font-medium underline">
                        {p.label}
                      </Link>
                    </td>
                    <td className="py-2 pr-4">{p.country_code}</td>
                    <td className="py-2 pr-4">
                      {p.jurisdiction_level}
                      {p.jurisdiction_key ? ` · ${p.jurisdiction_key}` : ""}
                    </td>
                    <td className="py-2 pr-4">
                      {p.effective_from ?? "—"}
                      {p.effective_to ? ` to ${p.effective_to}` : ""}
                    </td>
                    <td className="py-2 pr-4">{p.rule_count}</td>
                    <td className="py-2">
                      <Badge tone={packTone(p.status)}>{PACK_STATUS_LABELS[p.status]}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Card>

      <Card
        title="Jurisdiction profiles"
        actions={
          isAdmin && !newProfile ? (
            <Button
              variant="secondary"
              onClick={() => {
                setNewProfile(true);
              }}
            >
              New profile
            </Button>
          ) : null
        }
      >
        <p className="mb-3 text-sm text-slate-600">
          A profile records one jurisdiction&apos;s adopted code editions, utility or DISCOM process
          and submission checklist, each backed by evidence such as an official web page. India
          profiles name the state and DISCOM; US profiles name the AHJ and its adopted NEC edition.
          A second administrator verifies it, and it must be reviewed again by its due date. Until a
          verified profile is linked, project outputs say{" "}
          <span className="italic">
            &ldquo;Engineering worksheet &mdash; jurisdiction compliance not verified&rdquo;
          </span>
          .
        </p>
        {newProfile ? (
          <NewProfileForm
            onClose={() => {
              setNewProfile(false);
            }}
          />
        ) : null}
        {profiles.isPending ? <p className="text-sm text-slate-600">Loading profiles…</p> : null}
        {profiles.isError ? <Alert tone="error">{errorText(profiles.error)}</Alert> : null}
        {profiles.data?.length === 0 ? (
          <p className="text-sm text-slate-600">
            No jurisdiction profiles {isAdmin ? "yet" : "have been verified yet"}.
          </p>
        ) : null}
        {profiles.data?.length ? (
          <ul className="divide-y divide-slate-100">
            {profiles.data.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                <Link to={`/rules/jurisdictions/${p.id}`} className="font-medium underline">
                  {p.label}
                </Link>
                <Badge>{p.country_code}</Badge>
                <Badge tone={profileTone(p)}>{PROFILE_STATUS_LABELS[p.status]}</Badge>
                {p.status === "verified" && !p.current ? (
                  <Badge tone="warning">Review overdue</Badge>
                ) : null}
                {p.review_due_at ? (
                  <span className="text-slate-500">Review due {p.review_due_at}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </Card>

      <Card
        title="Standards source register"
        actions={
          isAdmin && !newSource ? (
            <Button
              variant="secondary"
              onClick={() => {
                setNewSource(true);
              }}
            >
              Add source
            </Button>
          ) : null
        }
      >
        <p className="mb-3 text-sm text-slate-600">
          Metadata and official links only. A rule can cite a source only after an administrator has
          checked its edition, amendments and the licensed copy. Published edition is not the same
          as the edition a jurisdiction has adopted.
        </p>
        {newSource ? (
          <SourceForm
            onClose={() => {
              setNewSource(false);
            }}
          />
        ) : null}
        {sources.isPending ? <p className="text-sm text-slate-600">Loading sources…</p> : null}
        {sources.isError ? <Alert tone="error">{errorText(sources.error)}</Alert> : null}
        {sources.data?.length === 0 ? (
          <p className="text-sm text-slate-600">No sources registered.</p>
        ) : null}
        <ul className="divide-y divide-slate-100">
          {sources.data?.map((s) => (
            <li key={s.id} className="space-y-1 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{s.label}</span>
                <Badge tone={sourceTone(s.status)}>{SOURCE_STATUS_LABELS[s.status]}</Badge>
                <Badge>{s.region}</Badge>
              </div>
              <p className="text-slate-700">{s.document_title}</p>
              {s.source_url ? (
                <a
                  href={s.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="break-all text-slate-600 underline"
                >
                  {s.source_url}
                </a>
              ) : null}
              {s.notes ? <p className="text-slate-600">{s.notes}</p> : null}
              {s.verified_by ? (
                <p className="text-xs text-slate-500">
                  Checked by {s.verified_by.full_name}
                  {s.verified_at ? ` on ${new Date(s.verified_at).toLocaleDateString()}` : ""}
                  {s.verification_note ? `: “${s.verification_note}”` : ""}
                </p>
              ) : null}
              {isAdmin ? <SourceStatusControl source={s} /> : null}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
