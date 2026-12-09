/** Pieces shared by the project wizard and the project page. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type SyntheticEvent } from "react";

import {
  ACCEPTED_FILE_TYPES,
  CATEGORY_LABELS,
  STATUS_LABELS,
  formatBytes,
  options,
} from "../api/labels";
import {
  projectsApi,
  type FileCategory,
  type IntakeReport,
  type Project,
  type ProjectStatus,
  type StoredFile,
} from "../api/projects";
import { rulesApi } from "../api/rules";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const STATUS_TONE: Partial<Record<ProjectStatus, "warning" | "success" | "danger">> = {
  data_incomplete: "warning",
  revision_required: "warning",
  on_hold: "warning",
  awaiting_client: "warning",
  awaiting_utility: "warning",
  authority_comments_received: "warning",
  cancelled: "danger",
};

const SCAN_LABELS: Record<StoredFile["malware_scan_status"], string> = {
  not_scanned: "Not virus-scanned",
  clean: "Virus-scanned: clean",
  infected: "Blocked by virus scan",
  failed: "Virus scan failed",
};

export function StatusBadge({ status }: { status: ProjectStatus }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{STATUS_LABELS[status]}</Badge>;
}

/**
 * Always visible while the project has no verified jurisdiction profile (blueprint 3, 23).
 * There is intentionally no green "compliant" state anywhere in the product.
 */
function LinkedProfileLine({ project }: { project: Project }) {
  const profile = project.jurisdiction.profile;
  if (!profile) return null;
  return (
    <p>
      Jurisdiction profile: <span className="font-medium">{profile.label}</span>
      {profile.linked_by ? `, linked by ${profile.linked_by.full_name}` : ""}
      {profile.linked_at ? ` on ${new Date(profile.linked_at).toLocaleDateString()}` : ""}
      {profile.review_due_at ? `. Next review due ${profile.review_due_at}` : ""}.
    </p>
  );
}

/** Link a verified, current jurisdiction profile of the project's country, or unlink it. */
function ProfileLinkControl({
  project,
  onChanged,
}: {
  project: Project;
  onChanged: (p: Project) => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [open, setOpen] = useState(false);
  const [choice, setChoice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const linked = project.jurisdiction.profile;
  const profiles = useQuery({
    queryKey: ["rules", "profiles", project.country_code],
    queryFn: () => rulesApi.profiles(project.country_code),
    enabled: open,
  });
  const link = useMutation({
    mutationFn: (profileId: string | null) =>
      projectsApi.linkJurisdictionProfile(orgId, project.id, profileId),
    onSuccess: (p) => {
      setOpen(false);
      setChoice("");
      setConfirmed(false);
      onChanged(p);
    },
  });
  const usable = (profiles.data ?? []).filter((p) => p.status === "verified" && p.current);
  if (!open) {
    return (
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          onClick={() => {
            setOpen(true);
          }}
        >
          {linked ? "Change jurisdiction profile" : "Link a verified jurisdiction profile"}
        </Button>
        {linked ? (
          <Button
            variant="secondary"
            busy={link.isPending}
            onClick={() => {
              link.mutate(null);
            }}
          >
            Unlink profile
          </Button>
        ) : null}
        {link.isError ? <Alert tone="error">{errorText(link.error)}</Alert> : null}
      </div>
    );
  }
  return (
    <form
      className="space-y-2 rounded-md border border-slate-200 bg-white p-3 text-slate-900"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (choice) link.mutate(choice);
      }}
    >
      {profiles.isPending ? <p>Loading verified profiles…</p> : null}
      {profiles.isError ? <Alert tone="error">{errorText(profiles.error)}</Alert> : null}
      {profiles.isSuccess && usable.length === 0 ? (
        <p>
          No verified, in-date jurisdiction profile exists for this country yet. Azra platform
          administrators add them under Standards &amp; rules.
        </p>
      ) : null}
      {usable.length > 0 ? (
        <>
          <SelectField
            label="Verified jurisdiction profile"
            value={choice}
            onChange={setChoice}
            options={[
              { value: "", label: "Choose a profile" },
              ...usable.map((p) => ({ value: p.id, label: p.label })),
            ]}
          />
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={confirmed}
              onChange={(e) => {
                setConfirmed(e.target.checked);
              }}
            />
            <span className="italic">{project.jurisdiction.link_statement}</span>
          </label>
        </>
      ) : null}
      {link.isError ? <Alert tone="error">{errorText(link.error)}</Alert> : null}
      <div className="flex gap-2">
        {usable.length > 0 ? (
          <Button type="submit" busy={link.isPending} disabled={!choice || !confirmed}>
            Link profile
          </Button>
        ) : null}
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

export function JurisdictionBanner({
  project,
  onChanged,
}: {
  project: Project;
  onChanged: (p: Project) => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const j = project.jurisdiction;
  const canLink = can("jurisdiction.acknowledge");
  const ack = useMutation({
    mutationFn: () => projectsApi.acknowledgeUnverified(orgId, project.id),
    onSuccess: onChanged,
  });
  if (j.verified_status === "verified") {
    return (
      <div
        role="status"
        className="space-y-2 rounded-md border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-950"
      >
        <p className="font-semibold">{j.label}</p>
        <LinkedProfileLine project={project} />
        <p>
          A verified profile records where the jurisdiction&apos;s requirements come from. It does
          not make the project compliant, permit-ready or approved.
        </p>
        {canLink ? <ProfileLinkControl project={project} onChanged={onChanged} /> : null}
      </div>
    );
  }
  return (
    <div
      role="status"
      className="space-y-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
    >
      <p className="font-semibold">{j.label}</p>
      <p>{j.message}</p>
      {j.profile ? <LinkedProfileLine project={project} /> : null}
      {j.profile?.problem && j.profile.problem !== j.message ? (
        <p className="font-medium">{j.profile.problem}</p>
      ) : null}
      {j.acknowledged ? (
        <p>
          Acknowledged by {j.acknowledged_by?.full_name ?? "a reviewer"}
          {j.acknowledged_at ? ` on ${new Date(j.acknowledged_at).toLocaleString()}` : ""}. This
          does not verify the jurisdiction.
        </p>
      ) : canLink ? (
        <div className="space-y-2">
          <p className="italic">{j.acknowledgement_statement}</p>
          {ack.isError ? <Alert tone="error">{errorText(ack.error)}</Alert> : null}
          <Button
            variant="secondary"
            busy={ack.isPending}
            onClick={() => {
              ack.mutate();
            }}
          >
            I acknowledge (engineering review)
          </Button>
        </div>
      ) : (
        <p>
          An engineer, project manager or administrator must acknowledge this before engineering
          starts.
        </p>
      )}
      {canLink ? <ProfileLinkControl project={project} onChanged={onChanged} /> : null}
    </div>
  );
}

export function IntakeChecklist({ report }: { report: IntakeReport }) {
  const groups: { level: "required" | "recommended"; title: string }[] = [
    { level: "required", title: "Required before engineering" },
    { level: "recommended", title: "Recommended" },
  ];
  return (
    <div className="space-y-4">
      {report.ready_for_engineering ? (
        <Alert tone="success">
          All required intake items are complete. This means the information is present, not that it
          has been checked.
        </Alert>
      ) : (
        <Alert tone="warning">
          {report.required_missing} required item{report.required_missing === 1 ? "" : "s"} missing.
          You can save and come back at any time.
        </Alert>
      )}
      {groups.map((g) => (
        <div key={g.level}>
          <h3 className="text-sm font-semibold">{g.title}</h3>
          <ul className="mt-2 space-y-1 text-sm">
            {report.items
              .filter((i) => i.level === g.level)
              .map((i) => (
                <li key={i.key} className="flex gap-2">
                  <span
                    aria-hidden="true"
                    className={i.complete ? "text-emerald-700" : "text-slate-400"}
                  >
                    {i.complete ? "✓" : "○"}
                  </span>
                  <span>
                    <span className="sr-only">{i.complete ? "Complete: " : "Missing: "}</span>
                    {i.label}
                    {i.complete ? null : (
                      <span className="block text-xs text-slate-500">{i.hint}</span>
                    )}
                  </span>
                </li>
              ))}
          </ul>
        </div>
      ))}
      <p className="text-xs text-slate-500">Intake policy version {report.policy_version}</p>
    </div>
  );
}

export function ProjectFiles({
  project,
  onUploaded,
}: {
  project: Project;
  onUploaded?: () => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const [showOld, setShowOld] = useState(false);
  const [category, setCategory] = useState<FileCategory>("site_plan");
  const [description, setDescription] = useState("");
  const [replacing, setReplacing] = useState<string>("");
  const input = useRef<HTMLInputElement>(null);
  const files = useQuery({
    queryKey: ["files", orgId, project.id, showOld],
    queryFn: () => projectsApi.files(orgId, project.id, showOld),
  });
  const upload = useMutation({
    mutationFn: (file: File) =>
      projectsApi.upload(orgId, project.id, file, category, description, replacing || undefined),
    onSuccess: async () => {
      setDescription("");
      setReplacing("");
      if (input.current) input.current.value = "";
      await qc.invalidateQueries({ queryKey: ["files", orgId, project.id] });
      await qc.invalidateQueries({ queryKey: ["project", orgId, project.id] });
      await qc.invalidateQueries({ queryKey: ["activity", orgId, project.id] });
      onUploaded?.();
    },
  });
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    const file = input.current?.files?.[0];
    if (file) upload.mutate(file);
  };
  const current = (files.data ?? []).filter((f) => !f.superseded_by_file_id);

  return (
    <div className="space-y-4">
      {can("files.upload") ? (
        <form onSubmit={submit} className="grid items-end gap-3 sm:grid-cols-2" noValidate>
          <div>
            <label htmlFor="file-input" className="block text-sm font-medium text-slate-700">
              File
            </label>
            <input
              id="file-input"
              ref={input}
              type="file"
              accept={ACCEPTED_FILE_TYPES}
              className="mt-1 block w-full text-sm"
              aria-describedby="file-hint"
            />
            <p id="file-hint" className="mt-1 text-xs text-slate-500">
              PDF, images (PNG, JPEG, HEIC, TIFF), DWG, DXF, Excel, Word, CSV or text. Macro-enabled
              files are refused.
            </p>
          </div>
          <SelectField
            label="Category"
            value={category}
            onChange={(v) => {
              setCategory(v as FileCategory);
            }}
            options={options(CATEGORY_LABELS)}
          />
          <TextField
            label="Description (optional)"
            value={description}
            maxLength={300}
            onChange={(e) => {
              setDescription(e.target.value);
            }}
          />
          <SelectField
            label="Replaces an earlier file?"
            value={replacing}
            onChange={setReplacing}
            options={[
              { value: "", label: "No, this is a new document" },
              ...current.map((f) => ({
                value: f.id,
                label: `New version of ${f.original_filename} (v${String(f.version)})`,
              })),
            ]}
          />
          <div className="sm:col-span-2">
            {upload.isError ? <Alert tone="error">{errorText(upload.error)}</Alert> : null}
            {upload.isSuccess ? (
              <Alert tone="success">Uploaded {upload.data.original_filename}.</Alert>
            ) : null}
            <Button type="submit" busy={upload.isPending} className="mt-2">
              Upload
            </Button>
          </div>
        </form>
      ) : null}
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={showOld}
          onChange={(e) => {
            setShowOld(e.target.checked);
          }}
        />
        Show replaced versions
      </label>
      {files.isPending ? (
        <p className="text-sm text-slate-600">Loading files…</p>
      ) : files.isError ? (
        <Alert tone="error">{errorText(files.error)}</Alert>
      ) : files.data.length === 0 ? (
        <p className="text-sm text-slate-600">No files uploaded yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {files.data.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <a
                  href={projectsApi.downloadUrl(orgId, project.id, f.id)}
                  className="font-medium underline"
                >
                  {f.original_filename}
                </a>{" "}
                <Badge>{CATEGORY_LABELS[f.category]}</Badge>{" "}
                {f.superseded_by_file_id ? <Badge tone="warning">Replaced</Badge> : null}
                <span className="block text-xs text-slate-500">
                  v{f.version} · {formatBytes(f.size_bytes)} ·{" "}
                  {f.uploaded_by?.full_name ?? "Unknown"} ·{" "}
                  {new Date(f.uploaded_at).toLocaleString()}
                  {f.description ? ` · ${f.description}` : ""}
                </span>
              </span>
              <span className="text-xs text-slate-500" title={`SHA-256 ${f.sha256}`}>
                {SCAN_LABELS[f.malware_scan_status]}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
