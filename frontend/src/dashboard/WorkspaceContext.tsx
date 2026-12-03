import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { PropsWithChildren } from "react";
import { useAuth } from "@/auth/AuthContext";

export interface Branch {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address: string | null;
  phone: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

interface WorkspaceValue {
  organizationId: string | null;
  organizationName: string;
  branches: Branch[];
  branchId: string | null;
  branchName: string;
  isLoadingBranches: boolean;
  setOrganizationId: (id: string) => void;
  setBranchId: (id: string | null) => void;
}

const WorkspaceContext = createContext<WorkspaceValue | null>(null);
const organizationPreference = "bizflow.selected-organization";
const branchPreference = "bizflow.selected-branch";

function readPreference(key: string): string | null {
  try { return window.localStorage.getItem(key); } catch { return null; }
}

function savePreference(key: string, value: string | null) {
  try {
    if (value) window.localStorage.setItem(key, value);
    else window.localStorage.removeItem(key);
  } catch {
    // Organization and branch preferences are optional when browser storage is unavailable.
  }
}

export function WorkspaceProvider({ children }: PropsWithChildren) {
  const { user, isAuthenticated, request } = useAuth();
  const organizations = user?.organizations.filter((item) => item.membership_status === "active") ?? [];
  const [organizationId, setOrganization] = useState<string | null>(() => readPreference(organizationPreference));
  const [branchId, setBranch] = useState<string | null>(() => readPreference(branchPreference));

  const selectedOrganization = organizations.find((item) => item.id === organizationId) ?? organizations[0];
  const selectedOrganizationId = selectedOrganization?.id ?? null;

  useEffect(() => {
    if (selectedOrganizationId !== organizationId) setOrganization(selectedOrganizationId);
    savePreference(organizationPreference, selectedOrganizationId);
  }, [organizationId, selectedOrganizationId]);

  const branchesQuery = useQuery({
    queryKey: ["workspace", selectedOrganizationId, "branches"],
    queryFn: () => request<Branch[]>(`/organizations/${selectedOrganizationId}/branches`),
    enabled: isAuthenticated && selectedOrganizationId !== null,
    staleTime: 60_000,
  });
  const branches = (branchesQuery.data ?? []).filter((branch) => branch.is_active);
  const selectedBranch = branches.find((item) => item.id === branchId);
  const selectedOrganizationAccess = organizations.find((item) => item.id === selectedOrganizationId);
  const canViewAllBranches = selectedOrganizationAccess?.permission_scopes.some(
    (scope) => scope.key === "dashboard.read" && scope.branch_id === null,
  ) ?? false;

  useEffect(() => {
    if (!branchesQuery.isLoading && branchId && !selectedBranch) {
      setBranch(canViewAllBranches ? null : branches[0]?.id ?? null);
    } else if (!branchesQuery.isLoading && !branchId && !canViewAllBranches && branches.length > 0) {
      setBranch(branches[0].id);
    }
    savePreference(branchPreference, branchId);
  }, [branchId, branches, branchesQuery.isLoading, canViewAllBranches, selectedBranch]);

  const setOrganizationId = useCallback((id: string) => {
    setOrganization(id);
    setBranch(null);
    savePreference(organizationPreference, id);
    savePreference(branchPreference, null);
  }, []);
  const setBranchId = useCallback((id: string | null) => {
    setBranch(id);
    savePreference(branchPreference, id);
  }, []);

  const value = useMemo<WorkspaceValue>(() => ({
    organizationId: selectedOrganizationId,
    organizationName: selectedOrganization?.name ?? "Select organization",
    branches,
    branchId: selectedBranch?.id ?? null,
    branchName: selectedBranch ? `${selectedBranch.name} · ${selectedBranch.code}` : "All branches",
    isLoadingBranches: branchesQuery.isLoading,
    setOrganizationId,
    setBranchId,
  }), [branches, branchesQuery.isLoading, selectedBranch, selectedOrganization?.name, selectedOrganizationId, setBranchId, setOrganizationId]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceValue {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return context;
}
