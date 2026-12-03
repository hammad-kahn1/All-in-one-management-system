import type { PropsWithChildren } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";

export function ProtectedRoute({ children }: PropsWithChildren) {
  const { isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return <p className="py-12 text-center text-muted-foreground">Checking your session…</p>;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return children;
}

export function PermissionRoute({
  permission,
  organizationId,
  branchId,
  children,
}: PropsWithChildren<{ permission: string; organizationId?: string; branchId?: string | null }>) {
  const { hasPermission, isLoading, isAuthenticated } = useAuth();
  if (isLoading) {
    return <p className="py-12 text-center text-muted-foreground">Checking your access…</p>;
  }
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (!hasPermission(permission, organizationId, branchId)) {
    return <Navigate to="/unauthorized" replace />;
  }
  return children;
}
