import type { PropsWithChildren } from "react";
import { PermissionRoute } from "@/auth/ProtectedRoute";
import { useWorkspace } from "@/dashboard/WorkspaceContext";

export function WorkspacePermission({ permission, branchScoped = true, children }: PropsWithChildren<{ permission: string; branchScoped?: boolean }>) {
  const { organizationId, branchId, isLoadingBranches } = useWorkspace();
  if (!organizationId) {
    return <section className="rounded-xl border bg-card p-8 text-center"><h1 className="text-xl font-semibold">No active organization</h1><p className="mt-2 text-sm text-muted-foreground">Your account is not an active member of an organization.</p></section>;
  }
  if (branchScoped && isLoadingBranches) {
    return <div className="h-48 animate-pulse rounded-xl border bg-card" aria-label="Checking branch access" />;
  }
  return <PermissionRoute permission={permission} organizationId={organizationId} branchId={branchScoped ? branchId : null}>{children}</PermissionRoute>;
}
