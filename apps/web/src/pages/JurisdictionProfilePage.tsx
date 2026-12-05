import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  PROFILE_STATUS_LABELS,
  profileTone,
  rulesApi,
  type ChecklistItem,
  type CodeEdition,
  type Evidence,
  type Profile,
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

function Rows<T>({
  title,
  rows,
  empty,
  blank,
  editable,
  onChange,
  render,
}: {
  title: string;
  rows: T[];
  empty: string;
  blank: T;
  editable: boolean;
  onChange: (rows: T[]) => void;
  render: (row: T, set: (row: T) => void, index: number) => ReactNode;
}) {
  return (
    <fieldset className="space-y-3">
      <legend className="text-sm font-semibold">{title}</legend>
      {rows.length === 0 ? <p className="text-sm text-slate-600">{empty}</p> : null}
      {rows.map((row, i) => (
        <div key={i} className="grid gap-2 rounded-md border border-slate-200 p-3 sm:grid-cols-2">
          {render(
            row,
            (next) => {
              onChange(rows.map((r, j) => (j === i ? next : r)));
            },
            i,
          )}
          {editable ? (
            <div className="sm:col-span-2">
              <Button
                variant="secondary"
                onClick={() => {
                  onChange(rows.filter((_, j) => j !== i));
                }}
              >
                Remove
              </Button>
            </div>
          ) : null}
        </div>
      ))}
      {editable ? (
        <Button
          variant="secondary"
          onClick={() => {
            onChange([...rows, blank]);
          }}
        >
          Add {title.toLowerCase().replace(/s$/, "")}
        </Button>
      ) : null}
    </fieldset>
  );
}

function ProfileForm({ profile, editable }: { profile: Profile; editable: boolean }) {
  const qc = useQueryClient();
  const india = profile.country_code === "IN";
  const [f, setF] = useState({
    state_region: profile.state_region,
    county_city: profile.county_city,
    authority_name: profile.authority_name,
    utility_name: profile.utility_name,
    regulator_name: profile.regulator_name,
    review_due_at: profile.review_due_at ?? "",
    notes: profile.notes,
  });
  const [codes, setCodes] = useState<CodeEdition[]>(profile.code_editions);
  const [checklist, setChecklist] = useState<ChecklistItem[]>(profile.checklist_items);
  const [evidence, setEvidence] = useState<Evidence[]>(profile.evidence);
  const save = useMutation({
    mutationFn: () =>
      rulesApi.updateProfile(profile.id, {
        ...f,
        review_due_at: f.review_due_at || null,
        code_editions: codes.map((c) => ({ ...c, adopted_from: c.adopted_from || null })),
        checklist_items: checklist,
        evidence: evidence.map((e) => ({ ...e, accessed: e.accessed || null })),
      }),
    onSuccess: (p) => {
      qc.setQueryData(["rules", "profile", p.id], p);
    },
  });
  const text = (key: keyof typeof f, label: string, hint?: string) => (
    <TextField
      label={label}
      hint={hint}
      value={f[key]}
      disabled={!editable}
      onChange={(e) => {
        setF((x) => ({ ...x, [key]: e.target.value }));
      }}
    />
  );
  return (
    <form
      className="space-y-6"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        {text("state_region", india ? "State / UT" : "State")}
        {text("county_city", india ? "District / city" : "County / city")}
        {text(
          "authority_name",
          india ? "Electrical inspector / CEIG office" : "AHJ (building department)",
        )}
        {text("utility_name", india ? "DISCOM (distribution licensee)" : "Utility")}
        {text("regulator_name", india ? "SERC" : "State adopting body")}
        <TextField
          label="Re-review due"
          type="date"
          hint="After this date projects show the profile as expired."
          value={f.review_due_at}
          disabled={!editable}
          onChange={(e) => {
            setF((x) => ({ ...x, review_due_at: e.target.value }));
          }}
        />
        <TextAreaField
          className="sm:col-span-2"
          label="Notes"
          value={f.notes}
          disabled={!editable}
          onChange={(e) => {
            setF((x) => ({ ...x, notes: e.target.value }));
          }}
        />
      </div>
      <Rows
        title="Adopted code editions"
        rows={codes}
        empty={
          india
            ? "None recorded."
            : "None recorded. A US profile needs the NFPA 70 (NEC) edition this AHJ enforces."
        }
        blank={{ code: "", edition: "", amendments: "", adopted_from: null, evidence: "" }}
        editable={editable}
        onChange={setCodes}
        render={(c, set) => (
          <>
            <TextField
              label="Code"
              hint={india ? undefined : "e.g. NFPA 70"}
              value={c.code}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, code: e.target.value });
              }}
            />
            <TextField
              label="Adopted edition"
              value={c.edition}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, edition: e.target.value });
              }}
            />
            <TextField
              label="Local amendments"
              value={c.amendments}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, amendments: e.target.value });
              }}
            />
            <TextField
              label="In effect from"
              type="date"
              value={c.adopted_from ?? ""}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, adopted_from: e.target.value });
              }}
            />
            <TextField
              className="sm:col-span-2"
              label="Evidence of adoption"
              value={c.evidence}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, evidence: e.target.value });
              }}
            />
          </>
        )}
      />
      <Rows
        title="Checklist items"
        rows={checklist}
        empty="No submission checklist yet."
        blank={{ item: "", evidence: "" }}
        editable={editable}
        onChange={setChecklist}
        render={(c, set) => (
          <>
            <TextField
              label="Item, as the authority or utility lists it"
              value={c.item}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, item: e.target.value });
              }}
            />
            <TextField
              label="Where it comes from"
              value={c.evidence}
              disabled={!editable}
              onChange={(e) => {
                set({ ...c, evidence: e.target.value });
              }}
            />
          </>
        )}
      />
      <Rows
        title="Evidence documents"
        rows={evidence}
        empty="No evidence yet."
        blank={{ label: "", url: "", accessed: null }}
        editable={editable}
        onChange={setEvidence}
        render={(ev, set) => (
          <>
            <TextField
              label="Description"
              value={ev.label}
              disabled={!editable}
              onChange={(e) => {
                set({ ...ev, label: e.target.value });
              }}
            />
            <TextField
              label="Link or document reference"
              value={ev.url}
              disabled={!editable}
              onChange={(e) => {
                set({ ...ev, url: e.target.value });
              }}
            />
            <TextField
              label="Checked on"
              type="date"
              value={ev.accessed ?? ""}
              disabled={!editable}
              onChange={(e) => {
                set({ ...ev, accessed: e.target.value });
              }}
            />
          </>
        )}
      />
      {save.isError ? <Alert tone="error">{errorText(save.error)}</Alert> : null}
      {save.isSuccess ? <Alert tone="success">Saved.</Alert> : null}
      {editable ? (
        <Button type="submit" busy={save.isPending}>
          Save profile
        </Button>
      ) : null}
    </form>
  );
}

function NoteButton({
  label,
  noteLabel,
  variant = "primary",
  run,
}: {
  label: string;
  noteLabel: string;
  variant?: "primary" | "secondary" | "danger";
  run: (note: string) => Promise<Profile>;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const action = useMutation({
    mutationFn: () => run(note),
    onSuccess: async (p) => {
      qc.setQueryData(["rules", "profile", p.id], p);
      await qc.invalidateQueries({ queryKey: ["rules", "profiles"] });
      setOpen(false);
    },
  });
  if (!open)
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

function ProfileActions({ profile }: { profile: Profile }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [version, setVersion] = useState("");
  const [summary, setSummary] = useState("");
  const submit = useMutation({
    mutationFn: () => rulesApi.submitProfile(profile.id),
    onSuccess: (p) => {
      qc.setQueryData(["rules", "profile", p.id], p);
    },
  });
  const remove = useMutation({
    mutationFn: () => rulesApi.deleteProfile(profile.id),
    onSuccess: () => {
      void navigate("/rules");
    },
  });
  const copy = useMutation({
    mutationFn: () => rulesApi.newProfileVersion(profile.id, version, summary),
    onSuccess: (p) => {
      void navigate(`/rules/jurisdictions/${p.id}`);
    },
  });
  const own = profile.submitted_by?.id === me?.user.id;
  return (
    <div className="space-y-3">
      {profile.status === "draft" ? (
        <div className="flex flex-wrap gap-2">
          <Button
            busy={submit.isPending}
            disabled={profile.review_problems.length > 0}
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
      {profile.status === "in_review" ? (
        <>
          {own ? (
            <Alert tone="info">
              You submitted this profile, so a different platform administrator must check the
              evidence and verify it.
            </Alert>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {own ? null : (
              <NoteButton
                label="Verify profile"
                noteLabel="What you checked against the evidence"
                run={(note) => rulesApi.verifyProfile(profile.id, note)}
              />
            )}
            <NoteButton
              label="Return to draft"
              noteLabel="What needs to change"
              variant="secondary"
              run={(note) => rulesApi.rejectProfile(profile.id, note)}
            />
          </div>
        </>
      ) : null}
      {profile.status === "verified" ? (
        <NoteButton
          label="Withdraw profile"
          noteLabel="Reason (linked projects will show it as expired)"
          variant="danger"
          run={(note) => rulesApi.withdrawProfile(profile.id, note)}
        />
      ) : null}
      {profile.status === "verified" || profile.status === "withdrawn" ? (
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

export function JurisdictionProfilePage() {
  const { profileId = "" } = useParams();
  const { me } = useAuth();
  const isAdmin = me?.user.is_platform_admin ?? false;
  const profile = useQuery({
    queryKey: ["rules", "profile", profileId],
    queryFn: () => rulesApi.profile(profileId),
    enabled: Boolean(profileId),
  });
  if (profile.isPending) return <p className="text-slate-600">Loading profile…</p>;
  if (profile.isError) return <Alert tone="error">{errorText(profile.error)}</Alert>;
  const p = profile.data;
  const editable = isAdmin && p.status === "draft";
  return (
    <>
      <div>
        <p className="text-sm text-slate-500">
          <Link to="/rules" className="underline">
            Standards &amp; rules
          </Link>{" "}
          / {p.profile_key}
        </p>
        <h1 className="text-2xl font-semibold">{p.label}</h1>
        <div className="mt-2 flex flex-wrap gap-2">
          <Badge tone={profileTone(p)}>
            {p.status === "verified" && !p.current
              ? "Re-review overdue"
              : PROFILE_STATUS_LABELS[p.status]}
          </Badge>
          <Badge>{p.country_code === "IN" ? "India" : "United States"}</Badge>
          <Badge>{p.jurisdiction_level}</Badge>
        </div>
      </div>
      {p.status === "verified" ? (
        <Alert tone={p.current ? "success" : "warning"}>
          Verified by {p.verified_by?.full_name ?? "—"}
          {p.verified_at ? ` on ${new Date(p.verified_at).toLocaleDateString()}` : ""}. Re-review
          due {p.review_due_at ?? "—"}.{" "}
          {p.current
            ? "This records what the reviewer confirmed; it is not an authority approval."
            : "Past its re-review date: linked projects show their jurisdiction as expired."}
        </Alert>
      ) : null}
      {p.status === "withdrawn" ? (
        <Alert tone="warning">Withdrawn. Linked projects show their jurisdiction as expired.</Alert>
      ) : null}
      {p.review_problems.length ? (
        <Alert tone="warning">
          <p className="font-medium">Not ready for review:</p>
          <ul className="ml-4 list-disc">
            {p.review_problems.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </Alert>
      ) : null}
      {p.review_note && p.status === "draft" ? (
        <Alert tone="warning">Returned by the reviewer: “{p.review_note}”</Alert>
      ) : null}
      <Card title="Jurisdiction">
        <ProfileForm key={p.updated_at} profile={p} editable={editable} />
      </Card>
      {isAdmin ? (
        <Card title="Review and release">
          <ProfileActions profile={p} />
        </Card>
      ) : null}
    </>
  );
}

export function NewProfileForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [f, setF] = useState({
    profile_key: "",
    profile_version: "1",
    name: "",
    country_code: "IN" as "IN" | "US",
    jurisdiction_level: "utility" as Profile["jurisdiction_level"],
  });
  const create = useMutation({
    mutationFn: () => rulesApi.createProfile(f),
    onSuccess: (p) => {
      void navigate(`/rules/jurisdictions/${p.id}`);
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
        label="Profile key"
        hint="Stays the same across versions, e.g. in-dl-discom-name (lower case, dashes)."
        value={f.profile_key}
        onChange={(e) => {
          setF((x) => ({ ...x, profile_key: e.target.value }));
        }}
      />
      <TextField
        label="Profile name"
        value={f.name}
        onChange={(e) => {
          setF((x) => ({ ...x, name: e.target.value }));
        }}
      />
      <TextField
        label="Profile version"
        value={f.profile_version}
        onChange={(e) => {
          setF((x) => ({ ...x, profile_version: e.target.value }));
        }}
      />
      <SelectField
        label="Profile country"
        value={f.country_code}
        onChange={(v) => {
          setF((x) => ({
            ...x,
            country_code: v as "IN" | "US",
            jurisdiction_level: v === "IN" ? "utility" : "local",
          }));
        }}
        options={[
          { value: "IN", label: "India (state / DISCOM)" },
          { value: "US", label: "United States (AHJ / utility)" },
        ]}
      />
      <SelectField
        label="Profile level"
        value={f.jurisdiction_level}
        onChange={(v) => {
          setF((x) => ({ ...x, jurisdiction_level: v as Profile["jurisdiction_level"] }));
        }}
        options={[
          { value: "state", label: "State / UT" },
          { value: "utility", label: "Utility / DISCOM" },
          { value: "local", label: "Local (AHJ, county, city)" },
        ]}
      />
      {create.isError ? (
        <div className="sm:col-span-2">
          <Alert tone="error">{errorText(create.error)}</Alert>
        </div>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" busy={create.isPending}>
          Create draft profile
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
