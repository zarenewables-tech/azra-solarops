import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  clientReviewsApi,
  type ClientReview,
  type CommentInput,
  type ProjectClientReviews,
  type ReviewComment,
} from "../api/portal";
import { documentsApi } from "../api/documents";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card, SelectField, TextAreaField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import {
  ClientReviewHeader,
  ClientReviewMeta,
  CommentForm,
  CommentList,
  SharedDocuments,
} from "./clientReviewParts";

function ShareForm({
  projectId,
  data,
  onDone,
}: {
  projectId: string;
  data: ProjectClientReviews;
  onDone: (d: ProjectClientReviews) => void;
}) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [picked, setRevisionId] = useState("");
  const revisionId = picked || (data.shareable_revisions[0]?.id ?? "");
  const [message, setMessage] = useState("");
  const share = useMutation({
    mutationFn: () => clientReviewsApi.share(orgId, projectId, revisionId, message),
    onSuccess: (d) => {
      setMessage("");
      onDone(d);
    },
  });
  if (data.share_blockers.length > 0) {
    return (
      <Alert tone="info">
        <ul className="list-disc pl-5">
          {data.share_blockers.map((b) => (
            <li key={b}>{b}</li>
          ))}
        </ul>
      </Alert>
    );
  }
  return (
    <div className="space-y-3">
      {share.isError ? <Alert tone="error">{errorText(share.error)}</Alert> : null}
      {data.client_user_count === 0 ? (
        <Alert tone="warning">
          {data.client?.company_name ?? "The client"} has no client users yet. Invite a Client Admin
          on the Team page so someone can review and decide.
        </Alert>
      ) : null}
      <SelectField
        label="Approved revision to share"
        value={revisionId}
        options={data.shareable_revisions.map((r) => ({
          value: r.id,
          label: `Revision ${r.revision_code}`,
        }))}
        onChange={setRevisionId}
      />
      <TextAreaField
        label="Message to the client (optional)"
        rows={2}
        value={message}
        onChange={(e) => {
          setMessage(e.target.value);
        }}
      />
      <Button
        busy={share.isPending}
        disabled={!revisionId}
        onClick={() => {
          share.mutate();
        }}
      >
        {share.isPending ? "Sharing…" : `Share with ${data.client?.company_name ?? "client"}`}
      </Button>
      <p className="text-xs text-slate-500">
        The client sees the package approved in internal review and can comment, accept it or
        request a revision. Sharing does not issue the documents.
      </p>
    </div>
  );
}

function TeamReview({
  projectId,
  review,
  onChanged,
}: {
  projectId: string;
  review: ClientReview;
  onChanged: (d: ProjectClientReviews) => void;
}) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [reason, setReason] = useState("");
  const comment = useMutation({
    mutationFn: (body: CommentInput & { visibility?: "client" | "internal" }) =>
      clientReviewsApi.comment(orgId, projectId, review.id, {
        ...body,
        visibility: body.visibility ?? "client",
      }),
    onSuccess: onChanged,
  });
  const status = useMutation({
    mutationFn: ({ c, resolved }: { c: ReviewComment; resolved: boolean }) =>
      clientReviewsApi.setCommentStatus(orgId, projectId, review.id, c.id, resolved),
    onSuccess: onChanged,
  });
  const withdraw = useMutation({
    mutationFn: () => clientReviewsApi.withdraw(orgId, projectId, review.id, reason),
    onSuccess: onChanged,
  });
  const respond = can("client_review.respond");
  return (
    <div className="space-y-4 border-t border-slate-100 pt-4 first:border-t-0 first:pt-0">
      <ClientReviewHeader review={review} />
      <ClientReviewMeta review={review} />
      {review.status === "changes_requested" ? (
        <Alert tone="warning">
          The client requested changes. Start a new design revision, make the changes, and take it
          through internal review before sharing again.
        </Alert>
      ) : null}
      <SharedDocuments
        documents={review.documents}
        fileUrl={(fileId) => documentsApi.fileUrl(orgId, projectId, fileId)}
      />
      <div className="space-y-3">
        <h4 className="font-semibold">
          Comments ({review.open_comment_count} open of {review.comments.length})
        </h4>
        {status.isError ? <Alert tone="error">{errorText(status.error)}</Alert> : null}
        <CommentList
          comments={review.comments}
          documents={review.documents}
          showVisibility
          onStatus={
            respond
              ? (c, resolved) => {
                  status.mutate({ c, resolved });
                }
              : undefined
          }
          busyId={status.isPending ? status.variables.c.id : null}
        />
        {respond && review.status !== "withdrawn" ? (
          <CommentForm
            internal
            documents={review.documents}
            comments={review.comments}
            busy={comment.isPending}
            error={comment.isError ? errorText(comment.error) : null}
            onSubmit={(body) => comment.mutateAsync(body)}
          />
        ) : null}
      </div>
      {review.status === "open" && can("client_review.share") ? (
        <div className="flex flex-wrap items-end gap-3">
          {withdraw.isError ? <Alert tone="error">{errorText(withdraw.error)}</Alert> : null}
          <TextField
            label="Reason to withdraw"
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
            }}
            className="min-w-64 flex-1"
          />
          <Button
            variant="secondary"
            busy={withdraw.isPending}
            disabled={reason.trim().length < 3}
            onClick={() => {
              withdraw.mutate();
            }}
          >
            Withdraw from client
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/** Organisation side of the client review (project page). */
export function ClientReviewCard({ projectId }: { projectId: string }) {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const key = ["client-reviews", orgId, projectId];
  const data = useQuery({
    queryKey: key,
    queryFn: () => clientReviewsApi.get(orgId, projectId),
    enabled: Boolean(orgId && projectId) && can("documents.read"),
  });
  if (!can("documents.read")) return null;
  const onChanged = (d: ProjectClientReviews) => {
    qc.setQueryData(key, d);
    void qc.invalidateQueries({ queryKey: ["activity", orgId, projectId] });
  };
  return (
    <Card title="Client review">
      {data.isPending ? (
        <p className="text-slate-600">Loading client reviews…</p>
      ) : data.isError ? (
        <Alert tone="error">{errorText(data.error)}</Alert>
      ) : (
        <div className="space-y-6">
          <p className="text-xs text-slate-500">{data.data.notice}</p>
          {can("client_review.share") ? (
            <ShareForm projectId={projectId} data={data.data} onDone={onChanged} />
          ) : null}
          {data.data.reviews.length === 0 ? (
            <p className="text-sm text-slate-600">Nothing has been shared with the client yet.</p>
          ) : (
            data.data.reviews.map((r) => (
              <TeamReview key={r.id} projectId={projectId} review={r} onChanged={onChanged} />
            ))
          )}
        </div>
      )}
    </Card>
  );
}
