import { Link, Route, Routes } from "react-router";

import { AppLayout } from "./pages/AppLayout";
import { AuditPage } from "./pages/AuditPage";
import { BillingAdminPage } from "./pages/BillingAdminPage";
import { BillingPage } from "./pages/BillingPage";
import { CableTablesPage } from "./pages/CableTablesPage";
import { ClientsPage } from "./pages/ClientsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DesignPage } from "./pages/DesignPage";
import { EquipmentPage } from "./pages/EquipmentPage";
import { InvitePage } from "./pages/InvitePage";
import { LoginPage } from "./pages/LoginPage";
import { ForgotPasswordPage, ResetPasswordPage } from "./pages/PasswordResetPages";
import { PortalPage, PortalProjectPage } from "./pages/PortalPages";
import { ProjectDetailPage } from "./pages/ProjectDetailPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { QuotesPage } from "./pages/QuotesPage";
import { WorkloadPage } from "./pages/WorkloadPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { SystemHealthPage } from "./pages/SystemHealthPage";
import { JurisdictionProfilePage } from "./pages/JurisdictionProfilePage";
import { RulePackPage } from "./pages/RulePackPage";
import { RulesPage } from "./pages/RulesPage";
import { NewProjectPage, ProjectWizardPage } from "./pages/ProjectWizardPage";
import { AccountPage } from "./pages/AccountPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SignupPage } from "./pages/SignupPage";
import { TeamPage } from "./pages/TeamPage";

function NotFound() {
  return (
    <div className="p-8">
      <h1 className="text-lg font-semibold">Page not found</h1>
      <Link to="/" className="underline">
        Go to the dashboard
      </Link>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/invite" element={<InvitePage />} />
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="portal" element={<PortalPage />} />
        <Route path="portal/projects/:projectId" element={<PortalProjectPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="projects/new" element={<NewProjectPage />} />
        <Route path="projects/:projectId" element={<ProjectDetailPage />} />
        <Route path="projects/:projectId/edit" element={<ProjectWizardPage />} />
        <Route path="projects/:projectId/design" element={<DesignPage />} />
        <Route path="clients" element={<ClientsPage />} />
        <Route path="equipment" element={<EquipmentPage />} />
        <Route path="equipment/cable-tables" element={<CableTablesPage />} />
        <Route path="rules" element={<RulesPage />} />
        <Route path="rules/packs/:packId" element={<RulePackPage />} />
        <Route path="rules/jurisdictions/:profileId" element={<JurisdictionProfilePage />} />
        <Route path="team" element={<TeamPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="account" element={<AccountPage />} />
        <Route path="audit" element={<AuditPage />} />
        <Route path="billing" element={<BillingPage />} />
        <Route path="quotes" element={<QuotesPage />} />
        <Route path="workload" element={<WorkloadPage />} />
        <Route path="analytics" element={<AnalyticsPage />} />
        <Route path="admin/billing" element={<BillingAdminPage />} />
        <Route path="admin/system" element={<SystemHealthPage />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
