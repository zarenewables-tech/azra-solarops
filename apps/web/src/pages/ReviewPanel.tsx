import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { documentsApi } from "../api/documents";
import type { Revision } from "../api/equipment";
import { identityApi } from "../api/identity";
import {
  FINDING_STATUS_LABELS,
  RESULTS,
  REVIEW_STATUS_LABELS,
  SEVERITY_LABELS,
  evidenceUrl,
  reviewsApi,
  uploadEvidence,
  type ChecklistItem,
  type ChecklistResult,
  type Finding,
  type FindingSeverity,
  type Review,
  type ReviewState,
  type SignoffDecision,
  type SignoffType,
} from "../api/reviews";
import { useAuth } from "../auth/authState";
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckboxField,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { errorText } from "../components/ui/errorText";

type Ids = { orgId: string; projectId: string; revisionId: string };

const resultTone = (r: ChecklistResult) =>
  r === "PASS" ? "success" : r === "FAIL" ? "danger" : r === "WARNING" ? "warning" : "neutral";

const severityTone = (s: FindingSeverity) =>
  s === "critical" || s === "major" ? "danger" : s === "minor" ? "warning" : "neutral";

function useReviewMutation<T>(ids: Ids, fn: (v: T) => Promise<ReviewState>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (state) => {
      qc.setQueriesData({ queryKey: ["review", ids.orgId, ids.projectId, ids.revisionId] }, state);
      // The revision locks or unlocks with the review, so refresh the design screen too.
      await qc.invalidateQueries({ queryKey: ["design-revision", ids.orgId, ids.projectId] });
      await qc.invalidateQueries({ queryKey: ["design-revisions", ids.orgId, ids.projectId] });
    },
  });
}

function EvidencePicker({ onChange }: { onChange: (file: File | null) => void }) {
  return (
    <label className="block text-sm font-medium text-slate-700">
      Evidence file (optional)
      <input
        type="file"
        className="mt-1 block w-full text-sm"
        onChange={(e) => {
          onChange(e.target.files?.[0] ?? null);
        }}
      />
    </label>
  );
}

function EvidenceLink({ ids, fileId }: { ids: Ids; fileId: string | null }) {
  if (!fileId) return null;
  return (
    <a
      className="text-xs text-sky-700 underline"
      href={evidenceUrl(ids.orgId, ids.projectId, fileId)}
    >
      Evidence file
    </a>
  );
}

function ChecklistRow({
  ids,
  review,
  item,
  canCheck,
}: {
  ids: Ids;
  review: Review;
  item: ChecklistItem;
  canCheck: boolean;
}) {
  const [result, setResult] = useState<ChecklistResult>(item.result);
  const [note, setNote] = useState(item.note);
  const [file, setFile] = useState<File | null>(null);
  const save = useReviewMutation(ids, async () => {
    // A newly chosen file replaces the evidence; otherwise the current evidence is kept.
    const evidence = file
      ? await uploadEvidence(ids.orgId, ids.projectId, file)
      : item.evidence_file_id;
    return reviewsApi.setItem(ids.orgId, ids.projectId, ids.revisionId, review.id, item.id, {
      result,
      note,
      evidence_file_id: evidence,
    });
  });
  const dirty = result !== item.result || note !== item.note || file !== null;
  return (
    <li className="rounded-md border border-slate-200 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium">
          {item.position}. {item.title}
        </span>
        <Badge tone={resultTone(item.result)}>{item.result}</Badge>
      </div>
      {item.checked_by ? (
        <p className="mt-1 text-xs text-slate-500">
          Recorded by {item.checked_by.full_name}
          {item.note ? `: ${item.note}` : ""}{" "}
          <EvidenceLink ids={ids} fileId={item.evidence_file_id} />
        </p>
      ) : null}
      {canCheck ? (
        <div className="mt-2 grid gap-2 sm:grid-cols-[12rem_1fr_auto] sm:items-end">
          <SelectField
            label="Result"
            value={result}
            onChange={(v) => {
              setResult(v as ChecklistResult);
            }}
            options={RESULTS.map((r) => ({ value: r, label: r }))}
          />
          <TextField
            label="Note"
            value={note}
            hint={
              result === "FAIL" || result === "WARNING" || result === "NOT APPLICABLE"
                ? "Required for this result."
                : undefined
            }
            onChange={(e) => {
              setNote(e.target.value);
            }}
          />
          <Button
            variant="secondary"
            busy={save.isPending}
            disabled={!dirty}
            onClick={() => {
              save.mutate(undefined);
            }}
          >
            Save
          </Button>
          <div className="sm:col-span-3">
            <EvidencePicker onChange={setFile} />
          </div>
        </div>
      ) : null}
      {save.isError ? (
        <div className="mt-2">
          <Alert tone="error">{errorText(save.error)}</Alert>
        </div>
      ) : null}
    </li>
  );
}

function NewFinding({ ids, review }: { ids: Ids; review: Review }) {
  const { can } = useAuth();
  const members = useQuery({
    queryKey: ["members", ids.orgId],
    queryFn: () => identityApi.members(ids.orgId),
    enabled: can("members.read"),
  });
  const firstKey = review.items[0]?.item_key ?? "";
  const [category, setCategory] = useState(firstKey);
  const [severity, setSeverity] = useState<FindingSeverity>("major");
  const [description, setDescription] = useState("");
  const [document, setDocument] = useState("");
  const [field, setField] = useState("");
  const [assignee, setAssignee] = useState("");
  const [due, setDue] = useState("");
  const add = useReviewMutation(ids, () =>
    reviewsApi.addFinding(ids.orgId, ids.projectId, ids.revisionId, review.id, {
      category,
      severity,
      description,
      location: { document, field },
      assigned_to: assignee || null,
      due_date: due || null,
    }),
  );
  return (
    <form
      className="space-y-2 rounded-md border border-slate-200 p-3"
      aria-label="New finding"
      onSubmit={(e) => {
        e.preventDefault();
        add.mutate(undefined, {
          onSuccess: () => {
            setDescription("");
            setDocument("");
            setField("");
          },
        });
      }}
    >
      <p className="text-sm font-semibold">Raise a finding</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <SelectField
          label="Category"
          value={category}
          onChange={setCategory}
          options={review.items.map((i) => ({ value: i.item_key, label: i.title }))}
        />
        <SelectField
          label="Severity"
          value={severity}
          onChange={(v) => {
            setSeverity(v as FindingSeverity);
          }}
          options={Object.entries(SEVERITY_LABELS).map(([value, label]) => ({ value, label }))}
        />
        <TextField
          label="Document or sheet"
          value={document}
          onChange={(e) => {
            setDocument(e.target.value);
          }}
        />
        <TextField
          label="Field or location"
          value={field}
          onChange={(e) => {
            setField(e.target.value);
          }}
        />
        <SelectField
          label="Assigned to"
          value={assignee}
          onChange={setAssignee}
          options={[
            { value: "", label: "Not assigned" },
            ...(members.data ?? [])
              .filter((m) => m.status === "active" && !m.role.startsWith("client"))
              .filter((m) => m.role !== "external_reviewer")
              .map((m) => ({ value: m.user_id, label: `${m.full_name} (${m.role_label})` })),
          ]}
        />
        <TextField
          label="Due date"
          type="date"
          value={due}
          onChange={(e) => {
            setDue(e.target.value);
          }}
        />
      </div>
      <TextAreaField
        label="Description"
        value={description}
        required
        minLength={5}
        onChange={(e) => {
          setDescription(e.target.value);
        }}
      />
      {add.isError ? <Alert tone="error">{errorText(add.error)}</Alert> : null}
      <Button type="submit" busy={add.isPending}>
        Add finding
      </Button>
    </form>
  );
}

function FindingRow({ ids, finding, myId }: { ids: Ids; finding: Finding; myId: string }) {
  const { can } = useAuth();
  const [note, setNote] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const resolve = useReviewMutation(ids, async () => {
    const evidence = file ? await uploadEvidence(ids.orgId, ids.projectId, file) : null;
    return reviewsApi.resolve(ids.orgId, ids.projectId, ids.revisionId, finding.id, note, evidence);
  });
  const close = useReviewMutation(ids, (reopen: boolean) =>
    reopen
      ? reviewsApi.reopen(ids.orgId, ids.projectId, ids.revisionId, finding.id)
      : reviewsApi.close(ids.orgId, ids.projectId, ids.revisionId, finding.id),
  );
  const where = [finding.location.document, finding.location.field].filter(Boolean).join(" · ");
  const error = resolve.error ?? close.error;
  return (
    <li className="space-y-2 rounded-md border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold">Finding {finding.finding_number}</span>
        <Badge tone={severityTone(finding.severity)}>{SEVERITY_LABELS[finding.severity]}</Badge>
        <Badge tone={finding.status === "closed" ? "success" : "warning"}>
          {FINDING_STATUS_LABELS[finding.status]}
        </Badge>
        <span className="text-slate-500">{finding.category_title}</span>
      </div>
      <p className="text-sm whitespace-pre-wrap">{finding.description}</p>
      <p className="text-xs text-slate-500">
        {where ? `${where}. ` : ""}Raised by {finding.created_by?.full_name ?? "unknown"} in review{" "}
        {finding.review_number}
        {finding.assigned_to ? `; assigned to ${finding.assigned_to.full_name}` : ""}
        {finding.due_date ? `; due ${finding.due_date}` : ""}.
      </p>
      {finding.resolved_by ? (
        <p className="text-xs text-slate-600">
          Resolution by {finding.resolved_by.full_name}: {finding.resolution_note}{" "}
          <EvidenceLink ids={ids} fileId={finding.resolution_evidence_file_id} />
        </p>
      ) : null}
      {finding.closed_by ? (
        <p className="text-xs text-slate-600">Closed by {finding.closed_by.full_name}.</p>
      ) : null}
      {finding.status === "open" && can("findings.resolve") ? (
        <div className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-end">
          <TextField
            label="What was changed"
            value={note}
            onChange={(e) => {
              setNote(e.target.value);
            }}
          />
          <Button
            variant="secondary"
            busy={resolve.isPending}
            disabled={note.trim().length < 5}
            onClick={() => {
              resolve.mutate(undefined);
            }}
          >
            Mark resolved
          </Button>
          <div className="sm:col-span-2">
            <EvidencePicker onChange={setFile} />
          </div>
        </div>
      ) : null}
      {finding.status === "resolved" && can("qa.check") && finding.resolved_by?.id !== myId ? (
        <div className="flex flex-wrap gap-2">
          <Button
            busy={close.isPending}
            onClick={() => {
              close.mutate(false);
            }}
          >
            Close finding
          </Button>
          <Button
            variant="secondary"
            busy={close.isPending}
            onClick={() => {
              close.mutate(true);
            }}
          >
            Reopen
          </Button>
        </div>
      ) : null}
      {error ? <Alert tone="error">{errorText(error)}</Alert> : null}
    </li>
  );
}

function SignoffForm({
  ids,
  review,
  kind,
  statement,
  blockers,
}: {
  ids: Ids;
  review: Review;
  kind: SignoffType;
  statement: string;
  blockers: string[];
}) {
  const [comments, setComments] = useState("");
  const [confirm, setConfirm] = useState(false);
  const sign = useReviewMutation(ids, (decision: SignoffDecision) =>
    reviewsApi.sign(ids.orgId, ids.projectId, ids.revisionId, review.id, {
      review_type: kind,
      decision,
      comments,
      confirm,
    }),
  );
  const who = kind === "check" ? "Checker" : "Approving engineer";
  return (
    <section
      className="space-y-2 rounded-md border border-slate-300 bg-slate-50 p-3"
      aria-label={`${who} decision`}
    >
      <p className="text-sm font-semibold">{who} decision</p>
      {blockers.length > 0 ? (
        <Alert tone="warning">
          Approval is not possible yet: {blockers.join(" ")} You can still return it to the design
          team.
        </Alert>
      ) : null}
      <TextAreaField
        label="Comments"
        hint="Required when you return the revision to the design team."
        value={comments}
        onChange={(e) => {
          setComments(e.target.value);
        }}
      />
      <CheckboxField label={statement} checked={confirm} onChange={setConfirm} />
      {sign.isError ? <Alert tone="error">{errorText(sign.error)}</Alert> : null}
      <div className="flex flex-wrap gap-2">
        <Button
          busy={sign.isPending}
          disabled={!confirm || blockers.length > 0}
          onClick={() => {
            sign.mutate("approved");
          }}
        >
          {kind === "check" ? "Sign check" : "Approve revision (internal)"}
        </Button>
        <Button
          variant="secondary"
          busy={sign.isPending}
          disabled={!confirm || comments.trim() === ""}
          onClick={() => {
            sign.mutate("rejected");
          }}
        >
          Return to design team
        </Button>
      </div>
    </section>
  );
}

export function ReviewPanel({
  orgId,
  projectId,
  revision,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
}) {
  const { can, me } = useAuth();
  const myId = me?.user.id ?? "";
  const ids: Ids = { orgId, projectId, revisionId: revision.id };
  // Shares the package list cache with the document package card, so the review state is
  // read again when a new package becomes ready.
  const packages = useQuery({
    queryKey: ["document-packages", orgId, projectId, revision.id],
    queryFn: () => documentsApi.list(orgId, projectId, revision.id),
    enabled: can("documents.read"),
  });
  const readyId = packages.data?.find((p) => p.status === "ready")?.id ?? "";
  const state = useQuery({
    queryKey: ["review", orgId, projectId, revision.id, readyId],
    queryFn: () => reviewsApi.state(orgId, projectId, revision.id),
  });
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const submit = useMutation({
    mutationFn: () => reviewsApi.submit(orgId, projectId, revision.id, note),
    onSuccess: async () => {
      setNote("");
      await qc.invalidateQueries({ queryKey: ["review", orgId, projectId, revision.id] });
      await qc.invalidateQueries({ queryKey: ["design-revision", orgId, projectId] });
      await qc.invalidateQueries({ queryKey: ["design-revisions", orgId, projectId] });
    },
  });

  const data = state.data;
  const current = data?.reviews.find((r) => r.status === "in_check" || r.status === "checked");
  const earlier = data?.reviews.filter((r) => r !== current) ?? [];
  const submittedByMe = current?.submitted_by?.id === myId;
  const canCheck = can("qa.check") && current?.status === "in_check" && !submittedByMe;
  const checkedByMe = current?.signoffs.some((s) => s.reviewer.id === myId) ?? false;
  const canApprove =
    can("review.approve") && current?.status === "checked" && !submittedByMe && !checkedByMe;

  return (
    <Card title="Internal QA review">
      <p className="mb-3 text-sm text-slate-600">
        An independent checker reviews this revision against one draft package, records a result for
        each checklist item and raises findings. An approving engineer then signs it. This is an
        internal engineering record: it is not a permit, interconnection or authority approval, and
        it does not send anything to the client.
      </p>
      {state.isPending ? <p className="text-sm text-slate-600">Loading review…</p> : null}
      {state.isError ? <Alert tone="error">{errorText(state.error)}</Alert> : null}
      {data ? (
        <div className="space-y-4">
          {data.revision_status === "approved" && data.approved_by ? (
            <Alert tone="success">
              Revision {data.revision_code} was approved internally by {data.approved_by.full_name}
              {data.approved_at ? ` on ${new Date(data.approved_at).toLocaleString()}` : ""}. It is
              not yet issued to the client.
            </Alert>
          ) : null}

          {data.revision_status === "draft" && can("review.submit") ? (
            <div className="space-y-2">
              {data.submit_blockers.length > 0 ? (
                <Alert tone="info">{data.submit_blockers.join(" ")}</Alert>
              ) : (
                <TextAreaField
                  label="Note for the checker"
                  value={note}
                  onChange={(e) => {
                    setNote(e.target.value);
                  }}
                />
              )}
              {submit.isError ? <Alert tone="error">{errorText(submit.error)}</Alert> : null}
              <Button
                busy={submit.isPending}
                disabled={data.submit_blockers.length > 0}
                onClick={() => {
                  submit.mutate();
                }}
              >
                Submit for review
              </Button>
              <p className="text-xs text-slate-500">
                The revision can&apos;t be edited while it is reviewed.
              </p>
            </div>
          ) : null}

          {current ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">
                  Review {current.review_number} · draft package {current.package_number}
                </span>
                <Badge tone="warning">{REVIEW_STATUS_LABELS[current.status]}</Badge>
                <span className="text-slate-500">
                  Submitted by {current.submitted_by?.full_name ?? "unknown"} ·{" "}
                  {current.template_name} v{current.template_version}
                </span>
              </div>
              {current.submission_note ? (
                <p className="text-sm text-slate-700">“{current.submission_note}”</p>
              ) : null}
              {submittedByMe && can("qa.check") ? (
                <Alert tone="info">
                  You submitted this review, so another checker must check it.
                </Alert>
              ) : null}
              <ul className="space-y-2" aria-label="Checklist">
                {current.items.map((item) => (
                  <ChecklistRow
                    key={`${item.id}-${item.result}-${item.note}`}
                    ids={ids}
                    review={current}
                    item={item}
                    canCheck={canCheck}
                  />
                ))}
              </ul>
              {canCheck ? <NewFinding ids={ids} review={current} /> : null}
            </div>
          ) : null}

          <div>
            <h3 className="mb-2 text-sm font-semibold">
              Findings ({data.open_findings} not closed)
            </h3>
            {data.findings.length === 0 ? (
              <p className="text-sm text-slate-600">No findings on this revision.</p>
            ) : (
              <ul className="space-y-2">
                {data.findings.map((f) => (
                  <FindingRow key={f.id} ids={ids} finding={f} myId={myId} />
                ))}
              </ul>
            )}
          </div>

          {current && canCheck ? (
            <SignoffForm
              ids={ids}
              review={current}
              kind="check"
              statement={data.check_statement}
              blockers={data.check_blockers}
            />
          ) : null}
          {current && canApprove ? (
            <SignoffForm
              ids={ids}
              review={current}
              kind="approval"
              statement={data.approval_statement}
              blockers={data.approval_blockers}
            />
          ) : null}

          {[...(current ? [current] : []), ...earlier].some((r) => r.signoffs.length > 0) ? (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Sign-off record</h3>
              <ul className="space-y-1 text-sm">
                {[...(current ? [current] : []), ...earlier].flatMap((r) =>
                  r.signoffs.map((s) => (
                    <li key={s.id}>
                      Review {r.review_number}: {s.review_type === "check" ? "check" : "approval"}{" "}
                      <strong>{s.decision}</strong> by {s.reviewer.full_name} ({s.reviewer_role}) on{" "}
                      {new Date(s.signed_at).toLocaleString()}
                      {s.comments ? `: “${s.comments}”` : ""}
                    </li>
                  )),
                )}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
