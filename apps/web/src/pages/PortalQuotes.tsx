import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { quotesApi, quoteStatusText, money, type PortalQuote } from "../api/quotes";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, CheckboxField, TextAreaField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { QuoteView } from "./quoteParts";

type Decision = "approved" | "declined";

function QuoteDecision({ quote, onDone }: { quote: PortalQuote; onDone: () => void }) {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const qc = useQueryClient();
  const [decision, setDecision] = useState<Decision | "">("");
  const [comment, setComment] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const decide = useMutation({
    mutationFn: () =>
      quotesApi.portalDecide(orgId, quote.id, {
        decision: decision as Decision,
        comment,
        confirm_statement: confirmed,
      }),
    onSuccess: (out) => {
      qc.setQueryData(["portal-quotes", orgId], out);
      onDone();
    },
  });
  const needsComment = decision === "declined" && comment.trim().length < 3;
  return (
    <form
      aria-label={`Your decision on quote ${quote.quote_number}`}
      className="space-y-3 rounded-md border border-slate-200 p-4"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        decide.mutate();
      }}
    >
      {decide.isError ? <Alert tone="error">{errorText(decide.error)}</Alert> : null}
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-slate-700">Your decision</legend>
        {(
          [
            ["approved", "Approve this quote"],
            ["declined", "Decline this quote"],
          ] as const
        ).map(([value, label]) => (
          <label key={value} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name={`quote-decision-${quote.id}`}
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
        label={decision === "declined" ? "Why are you declining?" : "Comment (optional)"}
        value={comment}
        onChange={(e) => {
          setComment(e.target.value);
        }}
      />
      {decision ? (
        <CheckboxField
          label={decision === "approved" ? quote.approve_statement : quote.decline_statement}
          checked={confirmed}
          onChange={setConfirmed}
        />
      ) : null}
      <Button
        type="submit"
        busy={decide.isPending}
        disabled={!decision || !confirmed || needsComment}
      >
        Record decision
      </Button>
    </form>
  );
}

/** Quotes sent to the client company, with approve or decline (APP-26, ADR 0016). */
export function PortalQuotes() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const quotes = useQuery({
    queryKey: ["portal-quotes", orgId],
    queryFn: () => quotesApi.portal(orgId),
    enabled: Boolean(orgId),
  });
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card title="Quotes">
      {quotes.isPending ? <p className="text-sm text-slate-600">Loading quotes…</p> : null}
      {quotes.isError ? <Alert tone="error">{errorText(quotes.error)}</Alert> : null}
      {quotes.data?.length === 0 ? (
        <p className="text-sm text-slate-600">No quotes have been sent to you.</p>
      ) : null}
      {quotes.data && quotes.data.length > 0 ? (
        <ul className="divide-y divide-slate-100">
          {quotes.data.map((q) => {
            const waiting = q.status === "sent" && !q.expired;
            return (
              <li key={q.id} className="space-y-3 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      {q.quote_number} rev {q.revision} · {q.title}
                    </p>
                    <p className="text-sm text-slate-600">
                      {q.project_name} · {money(q.total, q.currency)} · valid until {q.valid_until}
                    </p>
                  </div>
                  <Badge
                    tone={waiting ? "warning" : q.status === "approved" ? "success" : "neutral"}
                  >
                    {waiting ? "Waiting for your decision" : quoteStatusText(q)}
                  </Badge>
                </div>
                {q.decided_by_name ? (
                  <p className="text-sm text-slate-600">
                    Decision by {q.decided_by_name}
                    {q.decided_at ? ` on ${new Date(q.decided_at).toLocaleDateString()}` : ""}
                    {q.decision_comment ? `: ${q.decision_comment}` : ""}
                  </p>
                ) : null}
                <Button
                  variant="secondary"
                  aria-expanded={open === q.id}
                  onClick={() => {
                    setOpen(open === q.id ? null : q.id);
                  }}
                >
                  {open === q.id ? "Hide quote" : "View quote"}
                </Button>
                {open === q.id ? (
                  <>
                    <QuoteView quote={q} />
                    {waiting && can("portal.decide") ? (
                      <QuoteDecision
                        quote={q}
                        onDone={() => {
                          setOpen(null);
                        }}
                      />
                    ) : null}
                    {waiting && !can("portal.decide") ? (
                      <p className="text-sm text-slate-600">
                        Your client admin can approve or decline this quote.
                      </p>
                    ) : null}
                  </>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </Card>
  );
}
