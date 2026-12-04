import { createContext, useContext } from "react";

import type { Me, MembershipSummary, Permission } from "../api/identity";

export interface AuthState {
  me: Me | null;
  loading: boolean;
  error: Error | null;
  membership: MembershipSummary | null;
  selectOrg: (orgId: string) => void;
  /** UI hint only: the API enforces every permission itself. */
  can: (permission: Permission) => boolean;
  setMe: (me: Me | null) => void;
}

export const AuthContext = createContext<AuthState | null>(null);

export const ME_QUERY_KEY = ["auth", "me"] as const;

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
