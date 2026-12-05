import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { documentsApi, packageName, type Comparison, type PackageSummary } from "../api/documents";
import { Alert, Badge, Card, SelectField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const lists = (c: Comparison): [string, string[]][] => [
  ["Documents added", c.documents_added],
  ["Documents removed", c.documents_removed],
  ["New notices", c.notices_added],
  ["Notices no longer shown", c.notices_removed],
];

const label = (p: PackageSummary) => `${packageName(p)} · Rev ${p.revision_code}`;

/** Compare the stored inputs of two document packages of the project (Sprint 8 part 3). */
export function PackageCompare({ orgId, projectId }: { orgId: string; projectId: string }) {
  const packages = useQuery({
    queryKey: ["project-packages", orgId, projectId],
    queryFn: () => documentsApi.projectPackages(orgId, projectId),
  });
  const ready = (packages.data ?? []).filter((p) => p.status === "ready");
  const [baseId, setBaseId] = useState("");
  const [otherId, setOtherId] = useState("");
  const base = baseId || ready[1]?.id || "";
  const other = otherId || ready[0]?.id || "";
  const comparison = useQuery({
    queryKey: ["package-compare", orgId, projectId, base, other],
    queryFn: () => documentsApi.compare(orgId, projectId, base, other),
    enabled: Boolean(base && other),
  });
  const data = comparison.data;
  const options = ready.map((p) => ({ value: p.id, label: label(p) }));

  return (
    <Card title="Compare package versions">
      <p className="mb-3 text-sm text-slate-600">
        Shows what changed in the design data between two packages: project details, equipment,
        strings, cables and calculation results. Who generated a package and when are left out.
      </p>
      {packages.isPending ? <p className="text-sm text-slate-600">Loading packages…</p> : null}
      {packages.isError ? <Alert tone="error">{errorText(packages.error)}</Alert> : null}
      {packages.isSuccess && ready.length < 2 ? (
        <p className="text-sm text-slate-600">
          Two finished packages are needed to compare. This project has {ready.length}.
        </p>
      ) : null}
      {ready.length >= 2 ? (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField
              label="Earlier package"
              value={base}
              onChange={setBaseId}
              options={options}
            />
            <SelectField
              label="Compare with"
              value={other}
              onChange={setOtherId}
              options={options}
            />
          </div>
          {comparison.isPending && base && other ? (
            <p className="text-sm text-slate-600">Comparing…</p>
          ) : null}
          {comparison.isError ? <Alert tone="error">{errorText(comparison.error)}</Alert> : null}
          {data ? (
            <div className="space-y-3">
              {data.same_content ? (
                <Alert tone="success">
                  Same design content. Only who generated the package, when, and its issue details
                  may differ.
                </Alert>
              ) : (
                <p className="text-sm">
                  <Badge tone="warning">{data.changes.length} change(s)</Badge>
                  {data.truncated ? " The first 500 are shown." : null}
                </p>
              )}
              {data.changes.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="min-w-full text-left text-sm">
                    <caption className="sr-only">Changes between the two packages</caption>
                    <thead className="text-slate-500">
                      <tr>
                        <th className="py-2 pr-4 font-medium">Section</th>
                        <th className="py-2 pr-4 font-medium">Item</th>
                        <th className="py-2 pr-4 font-medium">Field</th>
                        <th className="py-2 pr-4 font-medium">Before</th>
                        <th className="py-2 font-medium">After</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.changes.map((c, n) => (
                        <tr key={`${c.section}-${c.item}-${c.field}-${String(n)}`}>
                          <td className="py-2 pr-4">{c.section}</td>
                          <td className="py-2 pr-4">{c.item}</td>
                          <td className="py-2 pr-4">{c.field || "-"}</td>
                          <td className="py-2 pr-4 break-all">{c.before ?? "-"}</td>
                          <td className="py-2 break-all">{c.after ?? "-"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
              {lists(data).map(([title, rows]) =>
                rows.length > 0 ? (
                  <div key={title} className="text-sm">
                    <p className="font-semibold">{title}</p>
                    <ul className="ml-4 list-disc">
                      {rows.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  </div>
                ) : null,
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
