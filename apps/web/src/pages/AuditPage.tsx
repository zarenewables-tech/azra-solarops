import { useInfiniteQuery } from "@tanstack/react-query";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const EVENT_LABELS: Record<string, string> = {
  "organization.created": "Organisation created",
  "organization.updated": "Organisation settings changed",
  "member.invited": "Person invited",
  "member.invitation_revoked": "Invitation revoked",
  "member.joined": "Person joined",
  "member.updated": "Member role or status changed",
  "member.removed": "Member removed",
};

export function AuditPage() {
  const { membership } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const logs = useInfiniteQuery({
    queryKey: ["audit", orgId],
    queryFn: ({ pageParam }) => identityApi.auditLogs(orgId, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => (last.length === 50 ? last[last.length - 1]?.id : undefined),
    enabled: Boolean(orgId),
  });

  return (
    <Card title="Audit log">
      {logs.isPending ? (
        <p className="text-slate-600">Loading audit log…</p>
      ) : logs.isError ? (
        <Alert tone="error">{errorText(logs.error)}</Alert>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-slate-500">
                <tr>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    When
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Event
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    By
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    Details
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.data.pages.flat().map((e) => (
                  <tr key={e.id} className="align-top">
                    <td className="py-2 pr-4 whitespace-nowrap">
                      {new Date(e.created_at).toLocaleString()}
                    </td>
                    <td className="py-2 pr-4">{EVENT_LABELS[e.event_type] ?? e.event_type}</td>
                    <td className="py-2 pr-4">{e.actor_email ?? "System"}</td>
                    <td className="py-2 font-mono text-xs break-all text-slate-600">
                      {Object.keys(e.details).length ? JSON.stringify(e.details) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {logs.hasNextPage ? (
            <Button
              variant="secondary"
              className="mt-4"
              busy={logs.isFetchingNextPage}
              onClick={() => void logs.fetchNextPage()}
            >
              Load older events
            </Button>
          ) : null}
        </>
      )}
    </Card>
  );
}
