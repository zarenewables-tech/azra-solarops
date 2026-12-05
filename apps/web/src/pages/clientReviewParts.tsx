import { useState, type SyntheticEvent } from "react";

import {
  CLIENT_REVIEW_LABELS,
  clientReviewTone,
  type ClientReview,
  type CommentInput,
  type ReviewComment,
  type SharedDocument,
} from "../api/portal";
import { Alert, Badge, Button, SelectField, TextAreaField, TextField } from "../components/ui";

const when = (iso: string) => new Date(iso).toLocaleString();

export function ClientReviewHeader({ review }: { review: ClientReview }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="font-semibold">
        Review {review.review_number} · Revision {review.revision_code} · Package{" "}
        {review.package_number}
      </h3>
      <Badge tone={clientReviewTone(review.status)}>{CLIENT_REVIEW_LABELS[review.status]}</Badge>
      {review.revision_status === "superseded" ? (
        <Badge tone="warning">Superseded by a later revision</Badge>
      ) : null}
    </div>
  );
}

export function ClientReviewMeta({ review }: { review: ClientReview }) {
  return (
    <div className="space-y-1 text-sm text-slate-600">
      <p>
        Shared {when(review.shared_at)}
        {review.shared_by ? ` by ${review.shared_by.full_name}` : ""}.
      </p>
      {review.message ? <p className="whitespace-pre-line">Message: {review.message}</p> : null}
      {review.decided_at ? (
        <p>
          Client decision by {review.decided_by_name ?? "client"} on {when(review.decided_at)}
          {review.decision_comment ? `: ${review.decision_comment}` : "."}
        </p>
      ) : null}
      {review.decision_statement ? (
        <p className="text-xs text-slate-500">Confirmed statement: {review.decision_statement}</p>
      ) : null}
      {review.withdrawn_at ? (
        <p>
          Withdrawn {when(review.withdrawn_at)}
          {review.withdrawn_by ? ` by ${review.withdrawn_by.full_name}` : ""}:{" "}
          {review.withdraw_reason}
        </p>
      ) : null}
    </div>
  );
}

export function SharedDocuments({
  documents,
  fileUrl,
}: {
  documents: SharedDocument[];
  fileUrl: (fileId: string) => string;
}) {
  if (documents.length === 0) {
    return <p className="text-sm text-slate-600">This package has no documents.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-slate-500">
          <tr>
            <th scope="col" className="py-2 pr-4 font-medium">
              Document
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Number
            </th>
            <th scope="col" className="py-2 font-medium">
              Files
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {documents.map((d) => (
            <tr key={d.id}>
              <td className="py-2 pr-4">{d.title}</td>
              <td className="py-2 pr-4 font-mono text-xs">
                {d.document_number} · {d.revision_code}
              </td>
              <td className="space-x-3 py-2">
                <a className="underline" href={fileUrl(d.file_id)}>
                  PDF<span className="sr-only"> of {d.title}</span>
                </a>
                {d.csv_file_id ? (
                  <a className="underline" href={fileUrl(d.csv_file_id)}>
                    CSV<span className="sr-only"> of {d.title}</span>
                  </a>
                ) : null}
                {d.dxf_file_id ? (
                  <a className="underline" href={fileUrl(d.dxf_file_id)}>
                    DXF<span className="sr-only"> of {d.title}</span>
                  </a>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-xs text-slate-500">DXF files are DXF, not DWG.</p>
    </div>
  );
}

export function CommentList({
  comments,
  documents,
  showVisibility,
  onStatus,
  busyId,
}: {
  comments: ReviewComment[];
  documents: SharedDocument[];
  showVisibility: boolean;
  onStatus?: ((comment: ReviewComment, resolved: boolean) => void) | undefined;
  busyId?: string | null | undefined;
}) {
  if (comments.length === 0) {
    return <p className="text-sm text-slate-600">No comments yet.</p>;
  }
  const docTitle = (id: string | null) => documents.find((d) => d.id === id)?.title;
  const byId = new Map(comments.map((c) => [c.id, c]));
  return (
    <ul className="space-y-3">
      {comments.map((c) => {
        const parent = c.reply_to_id ? byId.get(c.reply_to_id) : undefined;
        return (
          <li
            key={c.id}
            className={`rounded-md border p-3 text-sm ${
              c.visibility === "internal"
                ? "border-amber-200 bg-amber-50"
                : "border-slate-200 bg-white"
            }`}
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{c.author?.full_name ?? "Unknown"}</span>
              <Badge>{c.author_side === "client" ? "Client" : "Project team"}</Badge>
              {showVisibility && c.visibility === "internal" ? (
                <Badge tone="warning">Internal only</Badge>
              ) : null}
              <Badge tone={c.status === "resolved" ? "success" : "neutral"}>
                {c.status === "resolved" ? "Resolved" : "Open"}
              </Badge>
              <span className="text-xs text-slate-500">{when(c.created_at)}</span>
            </div>
            {parent ? (
              <p className="mt-1 text-xs text-slate-500">
                Reply to {parent.author?.full_name ?? "a comment"}: “{parent.text.slice(0, 80)}”
              </p>
            ) : null}
            {c.document_id || c.location ? (
              <p className="mt-1 text-xs text-slate-500">
                {[docTitle(c.document_id), c.location].filter(Boolean).join(" · ")}
              </p>
            ) : null}
            <p className="mt-1 whitespace-pre-line">{c.text}</p>
            {c.resolved_by && c.resolved_at ? (
              <p className="mt-1 text-xs text-slate-500">
                Resolved by {c.resolved_by.full_name} on {when(c.resolved_at)}
              </p>
            ) : null}
            {onStatus ? (
              <div className="mt-2">
                <Button
                  variant="secondary"
                  busy={busyId === c.id}
                  onClick={() => {
                    onStatus(c, c.status === "open");
                  }}
                >
                  {c.status === "open" ? "Mark resolved" : "Reopen"}
                </Button>
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function CommentForm({
  documents,
  comments,
  busy,
  error,
  onSubmit,
  internal,
}: {
  documents: SharedDocument[];
  comments: ReviewComment[];
  busy: boolean;
  error: string | null;
  onSubmit: (body: CommentInput & { visibility?: "client" | "internal" }) => Promise<unknown>;
  internal?: boolean;
}) {
  const [text, setText] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [location, setLocation] = useState("");
  const [replyTo, setReplyTo] = useState("");
  const [visibility, setVisibility] = useState<"client" | "internal">("client");
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    void onSubmit({
      text,
      document_id: documentId || null,
      location,
      reply_to_id: replyTo || null,
      ...(internal ? { visibility } : {}),
    }).then(() => {
      setText("");
      setLocation("");
      setReplyTo("");
    });
  };
  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      {error ? <Alert tone="error">{error}</Alert> : null}
      <TextAreaField
        label={internal ? "Comment or reply" : "Your comment"}
        required
        rows={3}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
        }}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField
          label="Document (optional)"
          value={documentId}
          options={[
            { value: "", label: "Whole package" },
            ...documents.map((d) => ({ value: d.id, label: d.title })),
          ]}
          onChange={setDocumentId}
        />
        <TextField
          label="Where on the document (optional)"
          placeholder="e.g. Sheet 2, inverter schedule"
          value={location}
          onChange={(e) => {
            setLocation(e.target.value);
          }}
        />
        {comments.length > 0 ? (
          <SelectField
            label="Reply to (optional)"
            value={replyTo}
            options={[
              { value: "", label: "New comment" },
              ...comments.map((c) => ({
                value: c.id,
                label: `${c.author?.full_name ?? "Comment"}: ${c.text.slice(0, 50)}`,
              })),
            ]}
            onChange={setReplyTo}
          />
        ) : null}
        {internal ? (
          <SelectField
            label="Who can see it"
            value={visibility}
            options={[
              { value: "client", label: "Client and project team" },
              { value: "internal", label: "Project team only" },
            ]}
            onChange={(v) => {
              setVisibility(v as "client" | "internal");
            }}
          />
        ) : null}
      </div>
      <Button type="submit" busy={busy} disabled={!text.trim()}>
        {busy ? "Posting…" : "Post comment"}
      </Button>
    </form>
  );
}
