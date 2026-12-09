import { apiDelete, apiGet, apiPatch, apiPost, apiRequest, apiUrl } from "./client";

/** Mirrors apps/api/azra_api/identity/schemas.py. */
export type Role =
  | "org_owner"
  | "org_admin"
  | "sales_estimator"
  | "project_manager"
  | "design_engineer"
  | "cad_designer"
  | "qa_checker"
  | "approving_engineer"
  | "client_admin"
  | "client_viewer"
  | "external_reviewer";

export type Permission =
  | "org.read"
  | "org.update"
  | "members.read"
  | "members.manage"
  | "audit.read"
  | "billing.manage"
  | "billing.read"
  | "quotes.read"
  | "quotes.manage"
  | "tax_rates.manage"
  | "analytics.read"
  | "workload.manage"
  | "clients.read"
  | "clients.manage"
  | "projects.read"
  | "projects.create"
  | "projects.update"
  | "projects.status"
  | "files.read"
  | "files.upload"
  | "jurisdiction.acknowledge"
  | "rule_pack.select"
  | "equipment.read"
  | "equipment.manage"
  | "equipment.verify"
  | "design.read"
  | "design.edit"
  | "calculations.read"
  | "calculations.run"
  | "documents.read"
  | "documents.generate"
  | "documents.issue"
  | "qa.read"
  | "qa.templates_manage"
  | "review.submit"
  | "qa.check"
  | "findings.resolve"
  | "review.approve"
  | "client_review.share"
  | "client_review.respond"
  | "portal.read"
  | "portal.comment"
  | "portal.decide";

/** Client users belong to one client company and use only the client portal. */
export const CLIENT_ROLES: readonly Role[] = ["client_admin", "client_viewer"];
export const isClientRole = (role: Role) => CLIENT_ROLES.includes(role);

export interface Organization {
  id: string;
  legal_name: string;
  display_name: string;
  registration_country: string;
  default_currency: string;
  timezone: string;
  default_unit_system: "metric" | "imperial";
  logo_file_id?: string | null;
}

export interface MembershipSummary {
  membership_id: string;
  organization: Organization;
  role: Role;
  role_label: string;
  client_id?: string | null;
  permissions: Permission[];
}

export interface Me {
  user: {
    id: string;
    email: string;
    full_name: string;
    mfa_enabled: boolean;
    /** Platform Super Admin: rule-pack administration (the API enforces it). */
    is_platform_admin: boolean;
  };
  memberships: MembershipSummary[];
}

export interface Member {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  role_label: string;
  client_id?: string | null;
  status: "active" | "suspended";
  joined_at: string | null;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  role_label: string;
  client_id?: string | null;
  expires_at: string;
  created_at: string;
  email_sent: boolean | null;
}

export interface InvitationLookup {
  organization_name: string;
  email: string;
  role: Role;
  role_label: string;
  account_exists: boolean;
}

export interface RoleInfo {
  role: Role;
  label: string;
  permissions: Permission[];
}

export interface AuditEvent {
  id: string;
  event_type: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_name?: string | null;
  /** Plain-language wording from the API. */
  summary?: string;
  detail_lines?: string[];
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SignupInput {
  full_name: string;
  email: string;
  password: string;
  organization_name: string;
  country_code: "IN" | "US";
  timezone: string;
  accept_terms: boolean;
}

export type OrganizationUpdate = Partial<
  Pick<
    Organization,
    "legal_name" | "display_name" | "default_currency" | "timezone" | "default_unit_system"
  >
>;

const org = (id: string) => `/api/v1/organizations/${encodeURIComponent(id)}`;

/** Password accepted; the second step (authenticator or recovery code) is needed (ADR 0020). */
export interface MfaChallenge {
  mfa_required: true;
  challenge: string;
  expires_in_seconds: number;
}

export const isMfaChallenge = (value: Me | MfaChallenge): value is MfaChallenge =>
  "mfa_required" in value;

export interface MfaStatus {
  enabled: boolean;
  enabled_at: string | null;
  recovery_codes_left: number;
  required_for_platform_admin: boolean;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
  qr_code: string;
}

export const identityApi = {
  me: async (signal?: AbortSignal) =>
    (await apiGet<Me>("/api/v1/auth/me", signal ? { signal } : {})).data,
  login: (email: string, password: string) =>
    apiPost<Me | MfaChallenge>("/api/v1/auth/login", { email, password }),
  mfaVerify: (challenge: string, code: string) =>
    apiPost<Me>("/api/v1/auth/mfa/verify", { challenge, code }),
  mfaStatus: async () => (await apiGet<MfaStatus>("/api/v1/auth/mfa")).data,
  mfaSetup: () => apiPost<MfaSetup>("/api/v1/auth/mfa/setup"),
  mfaEnable: (password: string, code: string) =>
    apiPost<{ recovery_codes: string[] }>("/api/v1/auth/mfa/enable", { password, code }),
  mfaDisable: (password: string, code: string) =>
    apiPost<undefined>("/api/v1/auth/mfa/disable", { password, code }),
  mfaRecoveryCodes: (password: string, code: string) =>
    apiPost<{ recovery_codes: string[] }>("/api/v1/auth/mfa/recovery-codes", { password, code }),
  signup: (input: SignupInput) => apiPost<Me>("/api/v1/auth/signup", input),
  logout: () => apiPost<undefined>("/api/v1/auth/logout"),
  requestPasswordReset: (email: string) =>
    apiPost<{ detail: string }>("/api/v1/auth/password-reset", { email }),
  confirmPasswordReset: (token: string, new_password: string) =>
    apiPost<undefined>("/api/v1/auth/password-reset/confirm", { token, new_password }),
  lookupInvitation: async (token: string) =>
    (
      await apiGet<InvitationLookup>(
        `/api/v1/invitations/lookup?token=${encodeURIComponent(token)}`,
      )
    ).data,
  acceptInvitation: (token: string, full_name?: string, password?: string) =>
    apiPost<Me>("/api/v1/invitations/accept", { token, full_name, password }),

  updateOrganization: (orgId: string, body: OrganizationUpdate) =>
    apiPatch<Organization>(org(orgId), body),
  setLogo: async (orgId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return (await apiRequest<Organization>("POST", `${org(orgId)}/logo`, form)).data;
  },
  removeLogo: async (orgId: string) =>
    (await apiRequest<Organization>("DELETE", `${org(orgId)}/logo`)).data,
  logoUrl: (orgId: string, fileId: string) => apiUrl(`${org(orgId)}/logo?v=${fileId}`),
  roles: async (orgId: string) => (await apiGet<RoleInfo[]>(`${org(orgId)}/roles`)).data,
  members: async (orgId: string) => (await apiGet<Member[]>(`${org(orgId)}/members`)).data,
  updateMember: (
    orgId: string,
    membershipId: string,
    body: { role?: Role; status?: Member["status"] },
  ) => apiPatch<Member>(`${org(orgId)}/members/${membershipId}`, body),
  removeMember: (orgId: string, membershipId: string) =>
    apiDelete(`${org(orgId)}/members/${membershipId}`),
  invitations: async (orgId: string) =>
    (await apiGet<Invitation[]>(`${org(orgId)}/invitations`)).data,
  invite: (orgId: string, email: string, role: Role, clientId?: string | null) =>
    apiPost<Invitation>(`${org(orgId)}/invitations`, {
      email,
      role,
      ...(clientId ? { client_id: clientId } : {}),
    }),
  revokeInvitation: (orgId: string, invitationId: string) =>
    apiDelete(`${org(orgId)}/invitations/${invitationId}`),
  auditLogs: async (orgId: string, before?: string) =>
    (
      await apiGet<AuditEvent[]>(
        `${org(orgId)}/audit-logs?limit=50${before ? `&before=${before}` : ""}`,
      )
    ).data,
};
