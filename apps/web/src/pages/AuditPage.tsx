import { useInfiniteQuery } from "@tanstack/react-query";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, Card } from "../components/ui";
import { errorText } from "../components/ui/errorText";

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
                    <td className="py-2 pr-4">{e.summary || e.event_type}</td>
                    <td className="py-2 pr-4">
                      {e.actor_name ?? e.actor_email ?? "System"}
                      {e.actor_name && e.actor_email ? (
                        <div className="text-xs text-slate-500">{e.actor_email}</div>
                      ) : null}
                    </td>
                    <td className="py-2 text-slate-600">
                      {e.detail_lines?.length ? (
                        <ul className="space-y-0.5">
                          {e.detail_lines.map((line) => (
                            <li key={line}>{line}</li>
                          ))}
                        </ul>
                      ) : (
                        "—"
                      )}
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
