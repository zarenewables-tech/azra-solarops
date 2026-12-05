import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { Revision } from "../api/equipment";
import {
  PACKAGE_STATUS_LABELS,
  documentsApi,
  packageName,
  packageTone,
  type DocumentPackage,
  type PackageSummary,
} from "../api/documents";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const POLL_MS = 2000;
const SLOW_QUEUE_MS = 30_000;

/** The current time, refreshed every few seconds while ``active``. */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      setNow(Date.now());
    }, POLL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [active]);
  return now;
}

function PackageDetail({
  orgId,
  projectId,
  revisionId,
  summary,
}: {
  orgId: string;
  projectId: string;
  revisionId: string;
  summary: PackageSummary;
}) {
  const detail = useQuery({
    queryKey: ["document-package", orgId, projectId, revisionId, summary.id, summary.status],
    queryFn: () => documentsApi.get(orgId, projectId, revisionId, summary.id),
  });
  const pkg: DocumentPackage | undefined = detail.data;
  const sld = pkg?.documents.find((d) => d.document_type === "single_line_diagram");
  const issued = summary.package_kind === "issue";
  const now = useNow(summary.status === "generating");
  const waiting =
    summary.status === "generating" &&
    summary.job?.status === "queued" &&
    now - new Date(summary.created_at).getTime() > SLOW_QUEUE_MS;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-semibold">
          {packageName(summary)} · Rev {summary.revision_code}
        </span>
        {issued && summary.status === "ready" ? (
          <Badge tone="success">Issued</Badge>
        ) : (
          <Badge tone={packageTone(summary.status)}>{PACKAGE_STATUS_LABELS[summary.status]}</Badge>
        )}
        <span className="text-slate-500">
          {issued
            ? `Issued by ${summary.issued_by?.full_name ?? "unknown"} from draft package ${String(summary.source_package_number ?? "?")} on `
            : `Requested by ${summary.generated_by?.full_name ?? "unknown"} on `}
          {new Date(summary.created_at).toLocaleString()}
        </span>
      </div>
      {summary.status === "generating" ? (
        <Alert tone="info">
          {waiting
            ? "Still waiting for the document worker. If this does not change in a few minutes, the worker may not be running; ask your administrator."
            : "Generating the documents. This page updates by itself."}
        </Alert>
      ) : null}
      {summary.status === "failed" ? (
        <Alert tone="error">
          {summary.failure_message ?? "The documents could not be generated."}{" "}
          {issued
            ? "The revision stays issued; an approving engineer can render the issued package again below."
            : "Nothing was issued. You can generate a new package."}
        </Alert>
      ) : null}
      {summary.notices.length > 0 ? (
        <Alert tone="warning">
          <p className="font-semibold">Before relying on this package</p>
          <ul className="ml-4 list-disc">
            {summary.notices.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </Alert>
      ) : null}
      {detail.isError ? <Alert tone="error">{errorText(detail.error)}</Alert> : null}
      {pkg && pkg.documents.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Document</th>
                <th className="py-2 pr-4 font-medium">Number</th>
                <th className="py-2 pr-4 font-medium">Revision</th>
                <th className="py-2 pr-4 font-medium">Status</th>
                <th className="py-2 font-medium">Files</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {pkg.documents.map((d) => (
                <tr key={d.id}>
                  <td className="py-2 pr-4">{d.title}</td>
                  <td className="py-2 pr-4 font-mono text-xs">{d.document_number}</td>
                  <td className="py-2 pr-4">{d.revision_code}</td>
                  <td className="py-2 pr-4">
                    {d.issue_status === "issued" ? (
                      <Badge tone="success">
                        Issued{d.approved_by ? ` · approved by ${d.approved_by.full_name}` : ""}
                      </Badge>
                    ) : (
                      <Badge tone="warning">Draft · not approved</Badge>
                    )}
                  </td>
                  <td className="space-x-3 py-2">
                    <a
                      className="underline"
                      href={documentsApi.fileUrl(orgId, projectId, d.file_id)}
                    >
                      PDF<span className="sr-only"> of {d.title}</span>
                    </a>
                    {d.csv_file_id ? (
                      <a
                        className="underline"
                        href={documentsApi.fileUrl(orgId, projectId, d.csv_file_id)}
                      >
                        CSV<span className="sr-only"> of {d.title}</span>
                      </a>
                    ) : null}
                    {d.dxf_file_id ? (
                      <a
                        className="underline"
                        href={documentsApi.fileUrl(orgId, projectId, d.dxf_file_id)}
                      >
                        DXF<span className="sr-only"> of {d.title}</span>
                      </a>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {sld?.svg_file_id ? (
        <figure className="space-y-1">
          <figcaption className="text-sm font-semibold">
            Single-line diagram preview (template)
          </figcaption>
          <div className="overflow-x-auto rounded-md border border-slate-200 bg-white p-2">
            <img
              src={documentsApi.fileUrl(orgId, projectId, sld.svg_file_id)}
              alt="Template single-line diagram generated from this revision's strings, inverters and cable runs"
              className="max-w-none"
            />
          </div>
          <p className="text-xs text-slate-500">
            Protection devices, isolators, earthing and metering are not drawn. The responsible
            engineer completes and checks the diagram. The DXF file is DXF, not DWG.
          </p>
        </figure>
      ) : null}
      {pkg && pkg.status === "ready" ? (
        <p className="text-xs break-all text-slate-500">
          Built from a snapshot of this revision (fingerprint {pkg.input_sha256.slice(0, 16)}…),
          document engine {pkg.document_engine_version}, templates {pkg.template_version}. PDF and
          DXF files are not DWG files.
        </p>
      ) : null}
    </div>
  );
}

export function DocumentPackages({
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
  const key = ["document-packages", orgId, projectId, revision.id];
  const [selected, setSelected] = useState<string | null>(null);
  const packages = useQuery({
    queryKey: key,
    queryFn: () => documentsApi.list(orgId, projectId, revision.id),
    refetchInterval: (q) =>
      q.state.data?.some((p) => p.status === "generating") ? POLL_MS : false,
  });
  const generate = useMutation({
    mutationFn: () => documentsApi.generate(orgId, projectId, revision.id),
    onSuccess: async (pkg) => {
      setSelected(pkg.id);
      await qc.invalidateQueries({ queryKey: key, exact: true });
    },
  });
  const list = packages.data ?? [];
  const current = list.find((p) => p.id === selected) ?? list[0];
  const final = revision.status === "issued" || revision.status === "superseded";

  return (
    <Card
      title="Document packages"
      actions={
        can("documents.generate") && !final ? (
          <Button
            busy={generate.isPending}
            onClick={() => {
              generate.mutate();
            }}
          >
            Generate draft package
          </Button>
        ) : null
      }
    >
      <p className="mb-3 text-sm text-slate-600">
        Builds the package index, a template single-line diagram, equipment, string and cable
        schedules, a bill of quantities and a report for the latest run of each calculation, from
        this revision exactly as it is now. Every page is marked as a draft. Checked-by and
        approved-by stay blank: generating a package never approves or issues anything.
      </p>
      {revision.status === "issued" ? (
        <Alert tone="info">
          Revision {revision.revision_code} is issued, so no new draft packages are made for it.
          Start a new revision for any change.
        </Alert>
      ) : null}
      {generate.isError ? <Alert tone="error">{errorText(generate.error)}</Alert> : null}
      {packages.isPending ? <p className="text-sm text-slate-600">Loading packages…</p> : null}
      {packages.isError ? <Alert tone="error">{errorText(packages.error)}</Alert> : null}
      {packages.isSuccess && list.length === 0 ? (
        <p className="text-sm text-slate-600">No packages have been generated for this revision.</p>
      ) : null}
      {list.length > 1 ? (
        <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Earlier packages">
          {list.map((p) => (
            <Button
              key={p.id}
              variant={p.id === current?.id ? "primary" : "secondary"}
              onClick={() => {
                setSelected(p.id);
              }}
            >
              {p.package_kind === "issue" ? "Issued package" : "Package"} {p.package_number}
            </Button>
          ))}
        </div>
      ) : null}
      {current ? (
        <PackageDetail
          orgId={orgId}
          projectId={projectId}
          revisionId={revision.id}
          summary={current}
        />
      ) : null}
    </Card>
  );
}
