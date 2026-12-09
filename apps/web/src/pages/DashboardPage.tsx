import { Link, Navigate } from "react-router";

import { useAuth } from "../auth/authState";
import { SystemStatus } from "../components/SystemStatus";
import { Card } from "../components/ui";
import { DashboardOverview } from "./dashboardParts";

export function EngineeringNotice() {
  return (
    <section
      aria-labelledby="engineering-notice-heading"
      className="rounded-xl border border-amber-300 bg-amber-50 p-6 text-amber-950"
    >
      <h2 id="engineering-notice-heading" className="font-semibold">
        Engineering responsibility
      </h2>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
        <li>This platform assists design production. It is not the engineer of record.</li>
        <li>A calculation PASS is not an authority approval or a complete design review.</li>
        <li>
          Adopted codes, utility, AHJ and DISCOM requirements must be verified for each site and
          submission date.
        </li>
        <li>
          Every issued package requires sign-off by the organisation&apos;s authorised engineer.
        </li>
      </ul>
    </section>
  );
}

export function DashboardPage() {
  const { me, membership, can } = useAuth();
  if (!me || !membership) return null;
  // Client users work only in the client portal.
  if (can("portal.read")) return <Navigate to="/portal" replace />;
  const shortcuts = [
    {
      to: "/projects",
      label: "Projects",
      text: "Intake, design revisions, calculations, document packages, QA and client review.",
      show: can("projects.read"),
    },
    {
      to: "/clients",
      label: "Clients",
      text: "Client companies and contacts. Client users are invited from the Team page.",
      show: can("clients.read"),
    },
    {
      to: "/equipment",
      label: "Equipment library",
      text: "Modules and inverters with datasheet ratings, checked by an engineer.",
      show: can("equipment.read"),
    },
    {
      to: "/rules",
      label: "Standards & rules",
      text: "Verified rule packs and jurisdiction profiles. None are active until reviewed.",
      show: true,
    },
    {
      to: "/workload",
      label: "Team & workload",
      text: "Who is working on what, capacity, unassigned projects and the QA queue.",
      show: can("analytics.read"),
    },
    {
      to: "/analytics",
      label: "Reports & analytics",
      text: "Throughput, turnaround, revisions and QA results over recent months.",
      show: can("analytics.read"),
    },
    {
      to: "/team",
      label: "Team",
      text: "Members, roles and invitations.",
      show: can("members.read"),
    },
  ];
  const org = membership.organization;
  return (
    <>
      <Card title={`Welcome, ${me.user.full_name}`}>
        <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
          <div>
            <dt className="text-slate-500">Organisation</dt>
            <dd className="font-medium">{org.display_name}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Your role</dt>
            <dd className="font-medium">{membership.role_label}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Registered in</dt>
            <dd className="font-medium">
              {org.registration_country === "IN" ? "India" : "United States"}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">Defaults</dt>
            <dd className="font-medium">
              {org.default_currency} ·{" "}
              {org.default_unit_system === "metric" ? "Metric" : "Imperial"} · {org.timezone}
            </dd>
          </div>
        </dl>
      </Card>
      {can("projects.read") ? <DashboardOverview orgId={org.id} /> : null}
      <Card title="Where to start">
        <ul className="grid gap-3 text-sm sm:grid-cols-2">
          {shortcuts
            .filter((s) => s.show)
            .map((s) => (
              <li key={s.to} className="rounded-md border border-slate-200 p-3">
                <Link to={s.to} className="font-medium underline">
                  {s.label}
                </Link>
                <p className="mt-1 text-slate-600">{s.text}</p>
              </li>
            ))}
        </ul>
      </Card>
      <SystemStatus />
      <EngineeringNotice />
    </>
  );
}
