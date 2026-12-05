import { Navigate } from "react-router";

import { useAuth } from "../auth/authState";
import { SystemStatus } from "../components/SystemStatus";
import { Card } from "../components/ui";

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
              {org.default_currency} · {org.default_unit_system} · {org.timezone}
            </dd>
          </div>
        </dl>
        <p className="mt-4 text-sm text-slate-600">
          Projects, clients and engineering tools arrive in the next releases.
        </p>
      </Card>
      <SystemStatus />
      <EngineeringNotice />
    </>
  );
}
