import { useMutation } from "@tanstack/react-query";
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router";

import { identityApi } from "../api/identity";
import { useAuth } from "../auth/authState";
import { Alert, Button, SelectField } from "../components/ui";
import { errorText } from "../components/ui/errorText";

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-2 text-sm font-medium ${isActive ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"}`;

export function AppLayout() {
  const { me, loading, error, membership, selectOrg, can, setMe } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const logout = useMutation({
    mutationFn: () => identityApi.logout(),
    onSettled: () => {
      setMe(null);
      void navigate("/login", { replace: true });
    },
  });

  if (loading) {
    return <p className="p-8 text-slate-600">Loading your account…</p>;
  }
  if (error) {
    return (
      <div className="p-8">
        <Alert tone="error">Could not load your account: {errorText(error)}</Alert>
      </div>
    );
  }
  if (!me) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-4">
            <span className="text-lg font-bold tracking-tight">Azra SolarOps</span>
            {me.memberships.length > 1 && membership ? (
              <SelectField
                label="Organisation"
                value={membership.organization.id}
                onChange={selectOrg}
                options={me.memberships.map((m) => ({
                  value: m.organization.id,
                  label: m.organization.display_name,
                }))}
                className="w-56"
              />
            ) : membership ? (
              <span className="text-sm text-slate-600">{membership.organization.display_name}</span>
            ) : null}
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-slate-600">
              {me.user.full_name}
              {membership ? ` · ${membership.role_label}` : ""}
            </span>
            <NavLink to="/account" className="text-slate-700 underline">
              My account
            </NavLink>
            <Button
              variant="secondary"
              busy={logout.isPending}
              onClick={() => {
                logout.mutate();
              }}
            >
              Sign out
            </Button>
          </div>
        </div>
        {membership ? (
          <nav aria-label="Main" className="mx-auto flex max-w-6xl flex-wrap gap-1 px-4 pb-2">
            {can("portal.read") ? (
              <NavLink to="/portal" className={navClass}>
                Client portal
              </NavLink>
            ) : (
              <NavLink to="/" end className={navClass}>
                Dashboard
              </NavLink>
            )}
            {can("projects.read") ? (
              <NavLink to="/projects" className={navClass}>
                Projects
              </NavLink>
            ) : null}
            {can("clients.read") ? (
              <NavLink to="/clients" className={navClass}>
                Clients
              </NavLink>
            ) : null}
            {can("equipment.read") ? (
              <NavLink to="/equipment" end className={navClass}>
                Equipment library
              </NavLink>
            ) : null}
            {can("equipment.read") ? (
              <NavLink to="/equipment/cable-tables" className={navClass}>
                Cable tables
              </NavLink>
            ) : null}
            {can("portal.read") ? null : (
              <NavLink to="/rules" className={navClass}>
                Standards &amp; rules
              </NavLink>
            )}
            {can("analytics.read") ? (
              <NavLink to="/workload" className={navClass}>
                Workload
              </NavLink>
            ) : null}
            {can("analytics.read") ? (
              <NavLink to="/analytics" className={navClass}>
                Analytics
              </NavLink>
            ) : null}
            {can("members.read") ? (
              <NavLink to="/team" className={navClass}>
                Team
              </NavLink>
            ) : null}
            {can("org.update") ? (
              <NavLink to="/settings" className={navClass}>
                Organisation settings
              </NavLink>
            ) : null}
            {can("audit.read") ? (
              <NavLink to="/audit" className={navClass}>
                Audit log
              </NavLink>
            ) : null}
            {can("quotes.read") ? (
              <NavLink to="/quotes" className={navClass}>
                Quotes
              </NavLink>
            ) : null}
            {can("billing.read") ? (
              <NavLink to="/billing" className={navClass}>
                Billing
              </NavLink>
            ) : null}
            {me.user.is_platform_admin ? (
              <NavLink to="/admin/billing" className={navClass}>
                Plans &amp; credits (Azra)
              </NavLink>
            ) : null}
            {me.user.is_platform_admin ? (
              <NavLink to="/admin/system" className={navClass}>
                System health (Azra)
              </NavLink>
            ) : null}
          </nav>
        ) : null}
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
        {membership ? (
          <Outlet />
        ) : (
          <Alert tone="info">
            You are not an active member of any organisation. Ask your administrator for an
            invitation, or create a company account after signing out.
          </Alert>
        )}
      </main>
    </div>
  );
}
