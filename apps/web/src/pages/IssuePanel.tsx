import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { Revision } from "../api/equipment";
import {
  PACKAGE_STATUS_LABELS,
  documentsApi,
  packageName,
  packageTone,
  type IssuePurpose,
  type IssueState,
} from "../api/documents";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, CheckboxField, TextAreaField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const POLL_MS = 2000;
const PURPOSES: IssuePurpose[] = ["A", "B", "C", "D"];

/** Issue an internally approved revision (Sprint 8 part 3). The approving engineer picks the
 * purpose and confirms the statement; the server re-renders the approved package as issued. */
export function IssuePanel({
  orgId,
  projectId,
  revision,
}: {
  orgId: string;
  projectId: string;
  revision: Revision;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const key = ["issue", orgId, projectId, revision.id];
  const state = useQuery({
    queryKey: key,
    queryFn: () => documentsApi.issueState(orgId, projectId, revision.id),
    enabled: revision.status === "approved" || revision.status === "issued",
    refetchInterval: (q) =>
      q.state.data?.issue_packages.some((p) => p.status === "generating") ? POLL_MS : false,
  });
  const [purpose, setPurpose] = useState<IssuePurpose | "">("");
  const [note, setNote] = useState("");
  const [confirm, setConfirm] = useState(false);
  const issue = useMutation({
    mutationFn: (p: IssuePurpose) =>
      documentsApi.issue(orgId, projectId, revision.id, { purpose: p, note, confirm }),
    onSuccess: async (data: IssueState) => {
      qc.setQueryData(key, data);
      setConfirm(false);
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["design-revision", orgId, projectId] }),
        qc.invalidateQueries({ queryKey: ["design-revisions", orgId, projectId] }),
        qc.invalidateQueries({ queryKey: ["document-packages", orgId, projectId] }),
        qc.invalidateQueries({ queryKey: ["project-packages", orgId, projectId] }),
      ]);
    },
  });

  if (revision.status !== "approved" && revision.status !== "issued") return null;
  const data = state.data;
  const latest = data?.issue_packages[0];
  const retryPurpose = data?.can_retry ? latest?.issue_purpose : null;
  const chosen: IssuePurpose | "" = retryPurpose ?? purpose;
  const canIssue = can("documents.issue");
  const formOpen =
    data && data.blockers.length === 0 && (data.revision_status === "approved" || data.can_retry);

  return (
    <Card title="Issue">
      <p className="mb-3 text-sm text-slate-600">
        Issuing makes the approved package final. The same content is rendered again as an issued
        package: the chosen issue purpose is ticked and the prepared, checked and approved names are
        copied from the recorded review sign-offs. The software adds no seal or signature. An issue
        is not a permit, interconnection, utility, DISCOM or authority approval. Issued revisions
        can no longer change; later changes need a new revision.
      </p>
      {state.isPending ? <p className="text-sm text-slate-600">Loading…</p> : null}
      {state.isError ? <Alert tone="error">{errorText(state.error)}</Alert> : null}
      {data ? (
        <div className="space-y-3">
          {data.revision_status === "issued" && latest ? (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold">{packageName(latest)}</span>
              <Badge tone={latest.status === "ready" ? "success" : packageTone(latest.status)}>
                {latest.status === "ready" ? "Issued" : PACKAGE_STATUS_LABELS[latest.status]}
              </Badge>
              <span className="text-slate-500">
                Issued by {latest.issued_by?.full_name ?? "unknown"}
                {data.issued_at ? ` on ${new Date(data.issued_at).toLocaleString()}` : ""}, from
                draft package {latest.source_package_number ?? "?"}. Open it under Document packages
                above.
              </span>
            </div>
          ) : null}
          {latest?.status === "generating" ? (
            <Alert tone="info">Rendering the issued documents. This updates by itself.</Alert>
          ) : null}
          {data.can_retry ? (
            <Alert tone="error">
              {latest?.failure_message ?? "The issued documents could not be rendered."} The
              revision stays issued. An approving engineer can render the issued package again.
            </Alert>
          ) : null}
          {data.revision_status === "approved" ? (
            <p className="text-sm">
              Approved package: draft package {data.approved_package_number ?? "?"}, checked by{" "}
              {data.checked_by ?? "?"} and approved by {data.approved_by ?? "?"}.
            </p>
          ) : null}
          {data.blockers.length > 0 && data.revision_status !== "issued" ? (
            <Alert tone="warning">
              <p className="font-semibold">This revision can't be issued yet</p>
              <ul className="ml-4 list-disc">
                {data.blockers.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
            </Alert>
          ) : null}
          {formOpen && data.warnings.length > 0 ? (
            <Alert tone="warning">
              <p className="font-semibold">The issued package will still say</p>
              <ul className="ml-4 list-disc">
                {data.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </Alert>
          ) : null}
          {formOpen && !canIssue ? (
            <p className="text-sm text-slate-600">Only an approving engineer can issue.</p>
          ) : null}
          {formOpen && canIssue ? (
            <section
              className="space-y-2 rounded-md border border-slate-300 bg-slate-50 p-3"
              aria-label="Issue decision"
            >
              <fieldset>
                <legend className="text-sm font-semibold">Issue purpose</legend>
                <div className="mt-1 grid gap-1 sm:grid-cols-2">
                  {PURPOSES.map((code) => (
                    <label key={code} className="flex items-center gap-2 text-sm">
                      <input
                        type="radio"
                        name={`purpose-${revision.id}`}
                        value={code}
                        checked={chosen === code}
                        disabled={Boolean(retryPurpose) && retryPurpose !== code}
                        onChange={() => {
                          setPurpose(code);
                          setConfirm(false);
                        }}
                      />
                      {code} - {data.purposes[code]}
                    </label>
                  ))}
                </div>
              </fieldset>
              {retryPurpose ? null : (
                <TextAreaField
                  label="Issue note (optional)"
                  hint="Shown on the package index, for example who the issue is for."
                  value={note}
                  maxLength={1000}
                  onChange={(e) => {
                    setNote(e.target.value);
                  }}
                />
              )}
              {chosen ? (
                <CheckboxField
                  label={data.statements[chosen]}
                  checked={confirm}
                  onChange={setConfirm}
                />
              ) : (
                <p className="text-sm text-slate-600">Choose a purpose to see the statement.</p>
              )}
              {issue.isError ? <Alert tone="error">{errorText(issue.error)}</Alert> : null}
              <Button
                busy={issue.isPending}
                disabled={!chosen || !confirm}
                onClick={() => {
                  if (chosen) issue.mutate(chosen);
                }}
              >
                {retryPurpose
                  ? "Render issued package again"
                  : `Issue revision ${revision.revision_code}`}
              </Button>
            </section>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
