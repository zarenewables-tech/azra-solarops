import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { Link, useParams } from "react-router";

import { STATUS_LABELS } from "../api/labels";
import {
  portalApi,
  type ClientDecision,
  type ClientReview,
  type CommentInput,
  type PortalProject,
} from "../api/portal";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, CheckboxField, TextAreaField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import {
  ClientReviewHeader,
  ClientReviewMeta,
  CommentForm,
  CommentList,
  SharedDocuments,
} from "./clientReviewParts";
import { PortalQuotes } from "./PortalQuotes";

/** Client portal: the client's own projects with packages shared for their review (APP-25). */
export function PortalPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const projects = useQuery({
    queryKey: ["portal", orgId],
    queryFn: () => portalApi.projects(orgId),
    enabled: Boolean(orgId) && can("portal.read"),
  });
  if (!can("portal.read")) {
    return <Alert tone="info">The client portal is for client users.</Alert>;
  }
  return (
    <>
      <Card title="Your projects">
        <p className="mb-4 text-sm text-slate-600">
          Documents {membership?.organization.display_name} has shared with you for review.
        </p>
        {projects.isPending ? (
          <p className="text-slate-600">Loading projects…</p>
        ) : projects.isError ? (
          <Alert tone="error">{errorText(projects.error)}</Alert>
        ) : projects.data.length === 0 ? (
          <p className="text-sm text-slate-600">
            No documents have been shared with you yet. You will get an email when documents are
            ready for your review.
          </p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {projects.data.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div>
                  <Link to={`/portal/projects/${p.id}`} className="font-medium underline">
                    {p.name}
                  </Link>
                  <p className="text-sm text-slate-600">
                    {p.project_number}
                    {p.location ? ` · ${p.location}` : ""} ·{" "}
                    {p.country_code === "IN" ? "India" : "United States"}
                  </p>
                </div>
                {p.awaiting_decision ? (
                  <Badge tone="warning">Waiting for your decision</Badge>
                ) : (
                  <Badge>Shared {new Date(p.latest_shared_at).toLocaleDateString()}</Badge>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <PortalQuotes />
    </>
  );
}

function DecisionForm({
  project,
  review,
  onDone,
}: {
  project: PortalProject;
  review: ClientReview;
  onDone: (p: PortalProject) => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [decision, setDecision] = useState<ClientDecision | "">("");
  const [comment, setComment] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const decide = useMutation({
    mutationFn: () =>
      portalApi.decide(orgId, project.id, review.id, decision as ClientDecision, comment),
    onSuccess: onDone,
  });
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    decide.mutate();
  };
  const needsComment = decision === "changes_requested" && comment.trim().length < 3;
  return (
    <form onSubmit={submit} className="space-y-3 rounded-md border border-slate-200 p-4" noValidate>
      <h4 className="font-semibold">Your decision</h4>
      {decide.isError ? <Alert tone="error">{errorText(decide.error)}</Alert> : null}
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-700">Choose one</legend>
        {(
          [
            ["accepted", "Accept these documents"],
            ["changes_requested", "Request a revision"],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name={`decision-${review.id}`}
              value={value}
              checked={decision === value}
              onChange={() => {
                setDecision(value);
                setConfirmed(false);
              }}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <TextAreaField
        label={decision === "changes_requested" ? "Changes needed" : "Comment (optional)"}
        rows={3}
        value={comment}
        onChange={(e) => {
          setComment(e.target.value);
        }}
        hint={
          decision === "changes_requested"
            ? "Describe what should change. The project team prepares a new revision."
            : undefined
        }
      />
      {decision ? (
        <CheckboxField
          label={project.decision_statements[decision]}
          checked={confirmed}
          onChange={setConfirmed}
        />
      ) : null}
      <Button
        type="submit"
        busy={decide.isPending}
        disabled={!decision || !confirmed || needsComment}
      >
        {decide.isPending ? "Recording…" : "Record decision"}
      </Button>
    </form>
  );
}

function PortalReview({
  project,
  review,
  onChanged,
}: {
  project: PortalProject;
  review: ClientReview;
  onChanged: (p: PortalProject) => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const comment = useMutation({
    mutationFn: (body: CommentInput) => portalApi.comment(orgId, project.id, review.id, body),
    onSuccess: onChanged,
  });
  const open = review.status === "open";
  return (
    <section
      className="space-y-4 rounded-xl bg-white p-6 shadow-sm"
      aria-label={`Review ${String(review.review_number)}`}
    >
      <ClientReviewHeader review={review} />
      <ClientReviewMeta review={review} />
      <SharedDocuments
        documents={review.documents}
        fileUrl={(fileId) => portalApi.fileUrl(orgId, project.id, fileId)}
      />
      <div className="space-y-3">
        <h4 className="font-semibold">Comments</h4>
        <CommentList
          comments={review.comments}
          documents={review.documents}
          showVisibility={false}
        />
        {open && can("portal.comment") ? (
          <CommentForm
            documents={review.documents}
            comments={review.comments}
            busy={comment.isPending}
            error={comment.isError ? errorText(comment.error) : null}
            onSubmit={(body) => comment.mutateAsync(body)}
          />
        ) : null}
      </div>
      {open ? (
        can("portal.decide") ? (
          <DecisionForm project={project} review={review} onDone={onChanged} />
        ) : (
          <Alert tone="info">
            Your client admin records the decision on these documents. You can view and download
            them.
          </Alert>
        )
      ) : null}
    </section>
  );
}

export function PortalProjectPage() {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const { projectId = "" } = useParams();
  const qc = useQueryClient();
  const key = ["portal", orgId, projectId];
  const project = useQuery({
    queryKey: key,
    queryFn: () => portalApi.project(orgId, projectId),
    enabled: Boolean(orgId && projectId),
  });
  const onChanged = (p: PortalProject) => {
    qc.setQueryData(key, p);
    void qc.invalidateQueries({ queryKey: ["portal", orgId], exact: true });
  };

  if (project.isPending) return <p className="text-slate-600">Loading project…</p>;
  if (project.isError) return <Alert tone="error">{errorText(project.error)}</Alert>;
  const p = project.data;
  return (
    <>
      <div>
        <p className="text-sm text-slate-500">
          <Link to="/portal" className="underline">
            Your projects
          </Link>{" "}
          / {p.project_number}
        </p>
        <h1 className="text-2xl font-semibold">{p.name}</h1>
        <p className="text-sm text-slate-600">
          {p.client.company_name}
          {p.location ? ` · ${p.location}` : ""} · Project status: {STATUS_LABELS[p.status]}
        </p>
      </div>
      <Alert tone="warning">{p.notice}</Alert>
      {p.issued_packages.map((ip) => (
        <section
          key={ip.id}
          className="space-y-3 rounded-lg border border-emerald-300 bg-white p-4"
          aria-label={`Issued package ${String(ip.package_number)}`}
        >
          <h3 className="font-semibold">
            Issued documents · Rev {ip.revision_code} · {ip.purpose}
          </h3>
          <p className="text-sm text-slate-600">
            Issued by the design team&apos;s approving engineer on{" "}
            {new Date(ip.issued_at).toLocaleDateString()}. These are the final documents of the
            revision you reviewed. They are not a permit, interconnection, utility, DISCOM or
            authority approval.
          </p>
          <SharedDocuments
            documents={ip.documents}
            fileUrl={(fileId) => portalApi.fileUrl(orgId, p.id, fileId)}
          />
        </section>
      ))}
      {p.reviews.map((r) => (
        <PortalReview key={r.id} project={p} review={r} onChanged={onChanged} />
      ))}
    </>
  );
}
