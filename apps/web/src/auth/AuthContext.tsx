import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState, type ReactNode } from "react";

import { ApiError } from "../api/client";
import { identityApi, type Me, type Permission } from "../api/identity";
import { AuthContext, ME_QUERY_KEY, type AuthState } from "./authState";

const ORG_KEY = "azra.currentOrgId";

async function fetchMe(signal: AbortSignal): Promise<Me | null> {
  try {
    return await identityApi.me(signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ME_QUERY_KEY,
    queryFn: ({ signal }) => fetchMe(signal),
    retry: false,
    staleTime: 60_000,
  });
  const [orgId, setOrgId] = useState<string | null>(() => localStorage.getItem(ORG_KEY));

  const me = query.data ?? null;
  const membership = useMemo(() => {
    if (!me || me.memberships.length === 0) return null;
    return me.memberships.find((m) => m.organization.id === orgId) ?? me.memberships[0] ?? null;
  }, [me, orgId]);

  const selectOrg = useCallback((id: string) => {
    localStorage.setItem(ORG_KEY, id);
    setOrgId(id);
  }, []);

  const setMe = useCallback(
    (value: Me | null) => {
      queryClient.setQueryData(ME_QUERY_KEY, value);
      if (value === null) queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    },
    [queryClient],
  );

  const can = useCallback(
    (permission: Permission) => membership?.permissions.includes(permission) ?? false,
    [membership],
  );

  const value = useMemo<AuthState>(
    () => ({
      me,
      loading: query.isPending,
      error: query.error,
      membership,
      selectOrg,
      can,
      setMe,
    }),
    [me, query.isPending, query.error, membership, selectOrg, can, setMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
