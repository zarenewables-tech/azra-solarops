import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { STATUS_LABELS, TYPE_LABELS, options } from "../api/labels";
import {
  projectsApi,
  type CountryCode,
  type ProjectFilters,
  type ProjectStatus,
} from "../api/projects";
import { useAuth } from "../auth/authState";
import { Alert, Badge, Button, Card, SelectField, TextField } from "../components/ui";
import { errorText } from "../components/ui/errorText";
import { StatusBadge } from "./projectParts";

const PAGE_SIZE = 25;

const SORT_OPTIONS = [
  { value: "updated_desc", label: "Recently updated" },
  { value: "due_asc", label: "Due date (soonest)" },
  { value: "number_asc", label: "Project number" },
  { value: "name_asc", label: "Name" },
  { value: "capacity_desc", label: "DC capacity (largest)" },
];

export function ProjectsPage() {
  const { membership, can } = useAuth();
  const orgId = membership?.organization.id ?? "";
  const [params] = useSearchParams();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<ProjectStatus | "">("");
  const [country, setCountry] = useState<CountryCode | "">("");
  const [sort, setSort] = useState("updated_desc");
  const [offset, setOffset] = useState(0);
  const clientId = params.get("client_id") ?? undefined;

  const filters: ProjectFilters = {
    q,
    status,
    country,
    sort,
    limit: PAGE_SIZE,
    offset,
    ...(clientId ? { client_id: clientId } : {}),
  };
  const projects = useQuery({
    queryKey: ["projects", orgId, filters],
    queryFn: () => projectsApi.list(orgId, filters),
    enabled: Boolean(orgId),
    placeholderData: keepPreviousData,
  });
  const resetPage = () => {
    setOffset(0);
  };

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Projects</h1>
        <div className="flex gap-2">
          <a
            href={projectsApi.exportUrl(orgId, filters)}
            className="inline-flex items-center rounded-md bg-white px-3 py-2 text-sm font-medium ring-1 ring-inset ring-slate-300 hover:bg-slate-50"
          >
            Export CSV
          </a>
          {can("projects.create") ? (
            <Link
              to="/projects/new"
              className="inline-flex items-center rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-700"
            >
              New project
            </Link>
          ) : null}
        </div>
      </div>
      <Card>
        <div className="grid gap-4 sm:grid-cols-4">
          <TextField
            label="Search"
            type="search"
            hint="Name, number, client or city"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              resetPage();
            }}
          />
          <SelectField
            label="Status"
            value={status}
            onChange={(v) => {
              setStatus(v as ProjectStatus | "");
              resetPage();
            }}
            options={[{ value: "", label: "All statuses" }, ...options(STATUS_LABELS)]}
          />
          <SelectField
            label="Country"
            value={country}
            onChange={(v) => {
              setCountry(v as CountryCode | "");
              resetPage();
            }}
            options={[
              { value: "", label: "India and US" },
              { value: "IN", label: "India" },
              { value: "US", label: "United States" },
            ]}
          />
          <SelectField label="Sort by" value={sort} onChange={setSort} options={SORT_OPTIONS} />
        </div>
        {clientId ? (
          <p className="mt-3 text-sm text-slate-600">
            Showing one client&apos;s projects.{" "}
            <Link to="/projects" className="underline">
              Show all
            </Link>
          </p>
        ) : null}
      </Card>
      <Card>
        {projects.isPending ? (
          <p className="text-sm text-slate-600">Loading projects…</p>
        ) : projects.isError ? (
          <Alert tone="error">{errorText(projects.error)}</Alert>
        ) : projects.data.items.length === 0 ? (
          <p className="text-sm text-slate-600">
            {q || status || country
              ? "No projects match these filters."
              : "No projects yet. Create one to start the intake."}
          </p>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-slate-500">
                  <tr>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Project
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Client
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Type
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Location
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      DC (kW)
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Status
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      PM
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Due
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {projects.data.items.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2 pr-4">
                        <Link to={`/projects/${p.id}`} className="font-medium underline">
                          {p.project_number}
                        </Link>
                        <div className="text-slate-600">{p.name}</div>
                      </td>
                      <td className="py-2 pr-4">{p.client?.company_name ?? "—"}</td>
                      <td className="py-2 pr-4">{TYPE_LABELS[p.project_type]}</td>
                      <td className="py-2 pr-4">
                        <Badge>{p.country_code}</Badge>{" "}
                        {[p.city_county, p.state_region].filter(Boolean).join(", ")}
                      </td>
                      <td className="py-2 pr-4">{p.target_dc_capacity_kw ?? "—"}</td>
                      <td className="py-2 pr-4">
                        <StatusBadge status={p.status} />
                      </td>
                      <td className="py-2 pr-4">{p.project_manager?.full_name ?? "—"}</td>
                      <td className="py-2">{p.due_date ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
              <span>
                {offset + 1}–{offset + projects.data.items.length} of {projects.data.total}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="secondary"
                  disabled={offset === 0}
                  onClick={() => {
                    setOffset(Math.max(0, offset - PAGE_SIZE));
                  }}
                >
                  Previous
                </Button>
                <Button
                  variant="secondary"
                  disabled={offset + PAGE_SIZE >= projects.data.total}
                  onClick={() => {
                    setOffset(offset + PAGE_SIZE);
                  }}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </>
  );
}
