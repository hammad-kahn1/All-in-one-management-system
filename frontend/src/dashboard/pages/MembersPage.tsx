import { useMemo, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import type { ColumnDef } from "@tanstack/react-table";
import { zodResolver } from "@hookform/resolvers/zod";
import { Clock3, Plus, RefreshCw, Search, Shield, UserRoundPlus, Users } from "lucide-react";
import { useForm } from "react-hook-form";
import { useSearchParams } from "react-router-dom";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/auth/FormField";
import { PageHeader, DataTable, Panel, StatusBadge, FormError, FormLabel } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { AdminRole, AuditPage, Member, MemberPage } from "@/services/adminApi";

const inviteSchema = z.object({
  full_name: z.string().trim().min(1, "Enter a name.").max(200),
  email: z.string().trim().email("Enter a valid email address."),
  role_id: z.string().uuid("Choose a role."),
  branch_id: z.string().optional(),
});
type InviteValues = z.infer<typeof inviteSchema>;

const roleSchema = z.object({
  role_ids: z.array(z.string().uuid()).min(1, "Choose at least one role."),
  branch_id: z.string().optional(),
});
type RoleValues = z.infer<typeof roleSchema>;

const column = createColumnHelper<Member>();

export function MembersPage() {
  const { request, hasPermission } = useAuth();
  const workspace = useWorkspace();
  const [params, setParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [queryDraft, setQueryDraft] = useState(params.get("search") ?? "");
  const [statusFilter, setStatusFilter] = useState(params.get("status") ?? "");
  const [roleFilter, setRoleFilter] = useState(params.get("role_id") ?? "");
  const [branchFilter, setBranchFilter] = useState(params.get("branch_id") ?? "selected");
  const [inviteOpen, setInviteOpen] = useState(params.get("invite") === "1");
  const [roleMember, setRoleMember] = useState<Member | null>(null);
  const [activityMember, setActivityMember] = useState<Member | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const canInvite = hasPermission("users.create", workspace.organizationId ?? undefined);
  const canUpdate = hasPermission("users.update", workspace.organizationId ?? undefined);
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const pageSize = 20;

  const rolesQuery = useQuery({
    queryKey: ["organization", workspace.organizationId, "roles"],
    queryFn: () => request<AdminRole[]>(`/organizations/${workspace.organizationId}/roles`),
    enabled: Boolean(workspace.organizationId && canInvite),
    staleTime: 60_000,
  });

  const membersPath = useMemo(() => {
    const values = new URLSearchParams({ offset: String(offset), limit: String(pageSize) });
    if (params.get("search")) values.set("search", params.get("search")!);
    if (params.get("status")) values.set("status", params.get("status")!);
    if (params.get("role_id")) values.set("role_id", params.get("role_id")!);
    const selectedBranch = params.get("branch_id");
    const branch = selectedBranch === "selected" || selectedBranch === null ? workspace.branchId : selectedBranch;
    if (branch && branch !== "all") values.set("branch_id", branch);
    return `/organizations/${workspace.organizationId}/users?${values.toString()}`;
  }, [offset, params, workspace.branchId, workspace.organizationId]);

  const membersQuery = useQuery({
    queryKey: ["organization", workspace.organizationId, "members", workspace.branchId, params.toString()],
    queryFn: () => request<MemberPage>(membersPath),
    enabled: Boolean(workspace.organizationId),
  });
  const activityQuery = useQuery({
    queryKey: ["organization", workspace.organizationId, "member-activity", activityMember?.membership_id, workspace.branchId],
    queryFn: () => request<AuditPage>(`/organizations/${workspace.organizationId}/users/${activityMember!.membership_id}/activity?limit=10${workspace.branchId ? `&branch_id=${workspace.branchId}` : ""}`),
    enabled: Boolean(workspace.organizationId && activityMember),
  });

  const inviteForm = useForm<InviteValues>({
    resolver: zodResolver(inviteSchema),
    defaultValues: { full_name: "", email: "", role_id: "", branch_id: "" },
  });
  const roleForm = useForm<RoleValues>({
    resolver: zodResolver(roleSchema),
    defaultValues: { role_ids: [], branch_id: "" },
  });

  const invalidateMembers = async () => {
    await queryClient.invalidateQueries({ queryKey: ["organization", workspace.organizationId, "members"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard", workspace.organizationId] });
  };

  const inviteMutation = useMutation({
    mutationFn: (values: InviteValues) => request<Member>(`/organizations/${workspace.organizationId}/users`, {
      method: "POST",
      body: JSON.stringify({
        full_name: values.full_name,
        email: values.email,
        assignments: [{ role_id: values.role_id, branch_id: values.branch_id || null }],
      }),
    }),
    onSuccess: async () => {
      setInviteOpen(false);
      setFormError(null);
      inviteForm.reset();
      const next = new URLSearchParams(params);
      next.delete("invite");
      setParams(next);
      await invalidateMembers();
    },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Invitation could not be sent."),
  });

  const roleMutation = useMutation({
    mutationFn: (values: RoleValues) => request<Member>(`/organizations/${workspace.organizationId}/users/${roleMember?.membership_id}/roles`, {
      method: "PUT",
      body: JSON.stringify({ assignments: values.role_ids.map((role_id) => ({ role_id, branch_id: values.branch_id || null })) }),
    }),
    onSuccess: async () => {
      setRoleMember(null);
      setFormError(null);
      await invalidateMembers();
    },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Role assignment could not be saved."),
  });

  const statusMutation = useMutation({
    mutationFn: ({ member, status }: { member: Member; status: "active" | "suspended" }) => request(`/organizations/${workspace.organizationId}/memberships/${member.membership_id}/status`, {
      method: "PATCH", body: JSON.stringify({ status }),
    }),
    onSuccess: invalidateMembers,
  });

  const resendMutation = useMutation({
    mutationFn: (member: Member) => request(`/organizations/${workspace.organizationId}/users/${member.membership_id}/resend-invitation`, { method: "POST" }),
    onSuccess: invalidateMembers,
  });

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = new URLSearchParams();
    if (queryDraft.trim()) next.set("search", queryDraft.trim());
    if (statusFilter) next.set("status", statusFilter);
    if (roleFilter) next.set("role_id", roleFilter);
    next.set("branch_id", branchFilter);
    setParams(next);
  }

  function openRoles(member: Member) {
    setFormError(null);
    setRoleMember(member);
    roleForm.reset({ role_ids: member.roles.map((role) => role.id), branch_id: member.roles.find((role) => role.branch_id)?.branch_id ?? "" });
  }

  const columns = useMemo<ColumnDef<Member, any>[]>(() => [
    column.accessor("full_name", {
      header: "Member",
      cell: (info) => <div className="flex min-w-[180px] items-center gap-3"><span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[10px] font-semibold text-primary">{info.row.original.full_name.split(/\s+/).map((part: string) => part[0]).slice(0, 2).join("").toUpperCase()}</span><div className="min-w-0"><p className="truncate font-medium">{info.row.original.full_name}</p><p className="truncate text-[10px] text-muted-foreground">{info.row.original.email}</p></div></div>,
    }),
    column.accessor("status", { header: "Status", cell: (info) => <StatusBadge value={info.getValue()} /> }),
    column.display({
      id: "roles",
      header: "Roles / branch access",
      cell: ({ row }) => <div className="max-w-[240px]">{row.original.roles.length ? row.original.roles.map((role) => <span key={`${role.id}-${role.branch_id ?? "org"}`} className="mb-1 mr-1 inline-flex rounded-md bg-muted px-2 py-1 text-[10px]">{role.name}{role.branch_name ? ` · ${role.branch_name}` : " · all branches"}</span>) : <span className="text-muted-foreground">No roles</span>}</div>,
    }),
    column.accessor("last_activity_at", { header: "Last activity", cell: (info) => info.getValue() ? new Date(info.getValue()!).toLocaleDateString() : <span className="text-muted-foreground">No activity</span> }),
    column.display({
      id: "actions",
      header: "Actions",
      cell: ({ row }) => <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" className="h-8 px-2 text-[11px]" onClick={() => setActivityMember(row.original)}><Clock3 className="size-3.5" />Activity</Button>
        {canUpdate && row.original.status !== "revoked" && <Button variant="ghost" size="sm" className="h-8 px-2 text-[11px]" onClick={() => openRoles(row.original)}><Shield className="size-3.5" />Roles</Button>}
        {canInvite && row.original.status === "invited" && <Button variant="ghost" size="icon" className="size-8" title="Resend invitation" disabled={resendMutation.isPending} onClick={() => resendMutation.mutate(row.original)}><RefreshCw className="size-3.5" /></Button>}
        {canUpdate && row.original.status === "active" && <Button variant="ghost" size="sm" className="h-8 px-2 text-[11px] text-amber-700" onClick={() => statusMutation.mutate({ member: row.original, status: "suspended" })}>Suspend</Button>}
        {canUpdate && row.original.status === "suspended" && <Button variant="ghost" size="sm" className="h-8 px-2 text-[11px]" onClick={() => statusMutation.mutate({ member: row.original, status: "active" })}>Restore</Button>}
      </div>,
    }),
  ], [canInvite, canUpdate, resendMutation.isPending, statusMutation]);

  const members = membersQuery.data;
  return <div className="space-y-6">
    <PageHeader eyebrow="Administration" title="Team members" description="Invite people, review organization membership, and manage role and branch access." actions={canInvite ? <Button onClick={() => setInviteOpen(true)}><Plus className="size-4" />Invite member</Button> : undefined} />
    <div className="grid gap-3 sm:grid-cols-3">
      <SummaryCard icon={<Users className="size-4" />} label="Organization members" value={members?.member_count ?? 0} />
      <SummaryCard icon={<UserRoundPlus className="size-4" />} label="Pending invitations" value={members?.status_counts.invited ?? 0} />
      <SummaryCard icon={<Shield className="size-4" />} label="Configured roles" value={rolesQuery.data?.length ?? "—"} />
    </div>

    <Panel title="Members" description="Search and filter people in this organization.">
      <form onSubmit={applyFilters} className="flex flex-col gap-2 border-b p-4 lg:flex-row">
        <div className="relative min-w-0 flex-1"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search members" placeholder="Search name or email" value={queryDraft} onChange={(event) => setQueryDraft(event.target.value)} className="h-10 w-full rounded-lg border bg-background pl-9 pr-3 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" /></div>
        <select aria-label="Filter by status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} className="h-10 rounded-lg border bg-background px-3 text-xs"><option value="">All statuses</option><option value="active">Active</option><option value="invited">Invited</option><option value="suspended">Suspended</option><option value="revoked">Revoked</option></select>
        {rolesQuery.data && <select aria-label="Filter by role" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)} className="h-10 rounded-lg border bg-background px-3 text-xs"><option value="">All roles</option>{rolesQuery.data.map((role) => <option key={role.id} value={role.id}>{role.name}</option>)}</select>}
        <select aria-label="Filter by branch" value={branchFilter} onChange={(event) => setBranchFilter(event.target.value)} className="h-10 rounded-lg border bg-background px-3 text-xs"><option value="selected">Selected branch{workspace.branchId ? ` · ${workspace.branchName}` : " · all branches"}</option><option value="all">All branches</option>{workspace.branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select>
        <Button type="submit" variant="outline" className="h-10"><Search className="size-4" />Apply</Button>
      </form>
      {membersQuery.isLoading ? <div className="p-10 text-center text-xs text-muted-foreground">Loading members…</div> : membersQuery.error ? <div className="p-5"><FormError>{membersQuery.error instanceof Error ? membersQuery.error.message : "Members could not be loaded."}</FormError></div> : <DataTable columns={columns} data={members?.items ?? []} emptyTitle="No members found" emptyDescription="Try changing the filters or invite a colleague to this organization." />}
      {members && <div className="flex items-center justify-between border-t px-5 py-3 text-[11px] text-muted-foreground"><span>{members.total ? `${offset + 1}–${Math.min(offset + pageSize, members.total)} of ${members.total}` : "0 members"}</span><div className="flex gap-2"><Button variant="outline" size="sm" disabled={offset <= 0} onClick={() => setParams((prev) => { const next = new URLSearchParams(prev); next.set("offset", String(Math.max(0, offset - pageSize))); return next; })}>Previous</Button><Button variant="outline" size="sm" disabled={offset + pageSize >= members.total} onClick={() => setParams((prev) => { const next = new URLSearchParams(prev); next.set("offset", String(offset + pageSize)); return next; })}>Next</Button></div></div>}
    </Panel>

    <Modal open={inviteOpen} onClose={() => { setInviteOpen(false); setFormError(null); }} title="Invite a team member" description="They will receive a secure email link to join the organization. Choose a role and optional branch scope.">
      <form className="space-y-4" onSubmit={inviteForm.handleSubmit((values) => { setFormError(null); inviteMutation.mutate(values); })}>
        {formError && <FormError>{formError}</FormError>}
        <FormField label="Full name" autoComplete="name" {...inviteForm.register("full_name")} error={inviteForm.formState.errors.full_name?.message} />
        <FormField label="Email address" type="email" autoComplete="email" {...inviteForm.register("email")} error={inviteForm.formState.errors.email?.message} />
        <div><FormLabel htmlFor="invite-role">Role</FormLabel><select id="invite-role" className="h-10 w-full rounded-lg border bg-background px-3 text-sm" {...inviteForm.register("role_id")}><option value="">Choose a role</option>{rolesQuery.data?.map((role) => <option key={role.id} value={role.id}>{role.name}</option>)}</select>{inviteForm.formState.errors.role_id?.message && <p className="mt-1 text-xs text-destructive">{inviteForm.formState.errors.role_id.message}</p>}</div>
        <div><FormLabel htmlFor="invite-branch">Branch access</FormLabel><select id="invite-branch" className="h-10 w-full rounded-lg border bg-background px-3 text-sm" {...inviteForm.register("branch_id")}><option value="">All branches</option>{workspace.branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></div>
        <div className="flex justify-end gap-2 pt-2"><Button type="button" variant="outline" onClick={() => setInviteOpen(false)}>Cancel</Button><Button type="submit" disabled={inviteMutation.isPending}>{inviteMutation.isPending ? "Sending…" : "Send invitation"}</Button></div>
      </form>
    </Modal>

    <Modal open={Boolean(roleMember)} onClose={() => { setRoleMember(null); setFormError(null); }} title="Manage member roles" description={roleMember ? `Set organization roles and branch scope for ${roleMember.full_name}.` : undefined}>
      <form className="space-y-4" onSubmit={roleForm.handleSubmit((values) => { setFormError(null); roleMutation.mutate(values); })}>
        {formError && <FormError>{formError}</FormError>}
        <fieldset className="space-y-2"><legend className="mb-2 text-xs font-medium">Roles</legend>{rolesQuery.data?.map((role) => <label key={role.id} className="flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 text-xs hover:bg-muted/30"><input type="checkbox" value={role.id} checked={roleForm.watch("role_ids").includes(role.id)} onChange={(event) => { const current = roleForm.getValues("role_ids"); roleForm.setValue("role_ids", event.target.checked ? [...current, role.id] : current.filter((id) => id !== role.id), { shouldValidate: true }); }} /><span className="flex-1">{role.name}</span><span className="text-[10px] text-muted-foreground">{role.is_system_role ? "System" : "Custom"}</span></label>)}</fieldset>
        {roleForm.formState.errors.role_ids?.message && <p className="text-xs text-destructive">{roleForm.formState.errors.role_ids.message}</p>}
        <div><FormLabel htmlFor="member-branch">Branch scope for selected roles</FormLabel><select id="member-branch" className="h-10 w-full rounded-lg border bg-background px-3 text-sm" {...roleForm.register("branch_id")}><option value="">All branches</option>{workspace.branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select><p className="mt-1 text-[10px] text-muted-foreground">This applies one branch scope to each selected role.</p></div>
        <div className="flex justify-end gap-2 pt-2"><Button type="button" variant="outline" onClick={() => setRoleMember(null)}>Cancel</Button><Button type="submit" disabled={roleMutation.isPending}>{roleMutation.isPending ? "Saving…" : "Save role access"}</Button></div>
      </form>
    </Modal>

    <Modal open={Boolean(activityMember)} onClose={() => setActivityMember(null)} title="Member activity" description={activityMember ? `${activityMember.full_name} · ${activityMember.email}` : undefined}>
      {activityQuery.isLoading ? <p className="text-xs text-muted-foreground">Loading activity…</p> : activityQuery.data?.items.length ? <ul className="space-y-2">{activityQuery.data.items.map((item) => <li key={item.id} className="rounded-lg border p-3"><p className="text-xs font-medium">{item.action.replaceAll(".", " ")}</p><p className="mt-1 text-[10px] text-muted-foreground">{item.entity_type} · {new Date(item.created_at).toLocaleString()}</p></li>)}</ul> : <div className="py-6 text-center text-xs text-muted-foreground">No activity has been recorded for this member.</div>}
    </Modal>
  </div>;
}

function SummaryCard({ icon, label, value }: { icon: ReactNode; label: string; value: number | string }) {
  return <div className="flex items-center gap-3 rounded-xl border bg-card px-4 py-4 shadow-sm"><span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">{icon}</span><div><p className="text-[10px] text-muted-foreground">{label}</p><p className="mt-0.5 text-lg font-semibold">{value}</p></div></div>;
}
