import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import {
  authenticatedRequest,
  publicRequest,
  refreshAccessToken,
  authenticatedBlobRequest,
  type AuthTokenResponse,
  type CurrentUser,
} from "@/services/authApi";

interface LoginCredentials {
  email: string;
  password: string;
}

interface AuthContextValue {
  user: CurrentUser | undefined;
  isLoading: boolean;
  isAuthenticated: boolean;
  authError: Error | null;
  login: (credentials: LoginCredentials) => Promise<void>;
  logout: () => Promise<void>;
  request: <T>(path: string, init?: RequestInit) => Promise<T>;
  download: (path: string, filename: string) => Promise<void>;
  hasPermission: (permission: string, organizationId?: string, branchId?: string | null) => boolean;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: PropsWithChildren) {
  const queryClient = useQueryClient();
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [isBootstrapping, setIsBootstrapping] = useState(true);

  const saveTokenResponse = useCallback((response: AuthTokenResponse) => {
    setAccessToken(response.access_token);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const response = await refreshAccessToken();
      saveTokenResponse(response);
    } catch {
      setAccessToken(null);
      queryClient.removeQueries({ queryKey: ["auth", "me"] });
    }
  }, [queryClient, saveTokenResponse]);

  useEffect(() => {
    let active = true;
    void refresh().finally(() => {
      if (active) setIsBootstrapping(false);
    });
    return () => {
      active = false;
    };
  }, [refresh]);

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: ({ signal }) =>
      authenticatedRequest<CurrentUser>(
        "/auth/me",
        accessToken!,
        { signal },
        (token) => setAccessToken(token),
      ),
    enabled: accessToken !== null,
    retry: false,
    staleTime: 30_000,
  });

  useEffect(() => {
    if (meQuery.error && !meQuery.isFetching) {
      setAccessToken(null);
      queryClient.removeQueries({ queryKey: ["auth", "me"] });
    }
  }, [meQuery.error, meQuery.isFetching, queryClient]);

  const login = useCallback(
    async (credentials: LoginCredentials) => {
      const response = await publicRequest<AuthTokenResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify(credentials),
      });
      queryClient.removeQueries({ queryKey: ["auth", "me"] });
      saveTokenResponse(response);
      const user = await authenticatedRequest<CurrentUser>(
        "/auth/me",
        response.access_token,
        {},
        (token) => setAccessToken(token),
      );
      queryClient.setQueryData(["auth", "me"], user);
    },
    [queryClient, saveTokenResponse],
  );

  const logout = useCallback(async () => {
    try {
      await publicRequest<void>("/auth/logout", { method: "POST" });
    } finally {
      setAccessToken(null);
      queryClient.removeQueries({ queryKey: ["auth", "me"] });
    }
  }, [queryClient]);

  const request = useCallback(
    async <T,>(path: string, init: RequestInit = {}) => {
      if (!accessToken) throw new Error("Sign in to continue");
      return authenticatedRequest<T>(
        path,
        accessToken,
        init,
        (token) => setAccessToken(token),
      );
    },
    [accessToken],
  );

  const download = useCallback(async (path: string, filename: string) => {
    if (!accessToken) throw new Error("Sign in to continue");
    const blob = await authenticatedBlobRequest(path, accessToken, (token) => setAccessToken(token));
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  }, [accessToken]);

  const hasPermission = useCallback(
    (permission: string, organizationId?: string, branchId?: string | null) => {
      const organizations = meQuery.data?.organizations ?? [];
      return organizations.some(
        (organization) =>
          (!organizationId || organization.id === organizationId) &&
          organization.membership_status === "active" &&
          organization.permission_scopes.some((scope) =>
            scope.key === permission && (scope.branch_id === null || (branchId !== undefined && branchId !== null && scope.branch_id === branchId)),
          ),
      );
    },
    [meQuery.data],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user: meQuery.data,
      isLoading: isBootstrapping || (accessToken !== null && meQuery.isLoading),
      isAuthenticated: Boolean(accessToken && meQuery.data),
      authError: meQuery.error instanceof Error ? meQuery.error : null,
      login,
      logout,
      request,
      download,
      hasPermission,
      refresh,
    }),
    [
      accessToken,
      download,
      hasPermission,
      isBootstrapping,
      login,
      logout,
      meQuery.data,
      meQuery.error,
      meQuery.isLoading,
      refresh,
      request,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
