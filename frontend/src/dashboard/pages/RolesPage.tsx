import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { zodResolver } from "@hookform/resolvers/zod";
import { LockKeyhole, Plus, Search, ShieldCheck, Users } from "lucide-react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/auth/FormField";
import { DataTable, EmptyState, FormError, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { AdminPermission, AdminRole } from "@/services/adminApi";
import type { ColumnDef } from "@tanstack/react-table";

const roleSchema = z.object({
  name: z.string().trim().min(2, "Role names need at least two characters.").max(120),
  description: z.string().max(2000),
  permission_keys: z.array(z.string()),
});
type RoleValues = z.infer<typeof roleSchema>;

export function RolesPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<AdminRole | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [deleting, setDeleting] = useState<AdminRole | null>(null);
  const [search, setSearch] = useState("");
  const [permissionSearch, setPermissionSearch] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const rolesQuery = useQuery({
    queryKey: ["organization", organizationId, "roles"],
    queryFn: () => request<AdminRole[]>(`/organizations/${organizationId}/roles`),
    enabled: Boolean(organizationId),
  });
  const permissionsQuery = useQuery({
    queryKey: ["organization", organizationId, "permissions", permissionSearch],
    queryFn: () => request<AdminPermission[]>(`/organizations/${organizationId}/permissions${permissionSearch ? `?search=${encodeURIComponent(permissionSearch)}` : ""}`),
    enabled: Boolean(organizationId),
  });
  const form = useForm<RoleValues>({
    resolver: zodResolver(roleSchema),
    defaultValues: { name: "", description: "", permission_keys: [] },
  });
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["organization", organizationId, "roles"] });
    await queryClient.invalidateQueries({ queryKey: ["organization", organizationId, "permissions"] });
  };

  const saveMutation = useMutation({
    mutationFn: (values: RoleValues) => request<AdminRole>(
      `/organizations/${organizationId}/roles${editing ? `/${editing.id}` : ""}`,
      { method: editing ? "PATCH" : "POST", body: JSON.stringify({ ...values, description: values.description || null }) },
    ),
    onSuccess: async () => { setEditorOpen(false); setEditing(null); setFormError(null); await refresh(); },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Role could not be saved."),
  });
  const deleteMutation = useMutation({
    mutationFn: (role: AdminRole) => request<void>(`/organizations/${organizationId}/roles/${role.id}`, { method: "DELETE" }),
    onSuccess: async () => { setDeleting(null); await refresh(); },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Role could not be deleted."),
  });

  const openCreate = () => {
    setEditing(null);
    setFormError(null);
    form.reset({ name: "", description: "", permission_keys: [] });
    setEditorOpen(true);
  };
  const openEdit = (role: AdminRole) => {
    setEditing(role);
    setFormError(null);
    form.reset({ name: role.name, description: role.description ?? "", permission_keys: role.permission_keys });
    setEditorOpen(true);
  };

  const visibleRoles = (rolesQuery.data ?? []).filter((role) => `${role.name} ${role.description ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  const permissionGroups = useMemo(() => {
    const groups = new Map<string, AdminPermission[]>();
    for (const permission of permissionsQuery.data ?? []) {
      groups.set(permission.category, [...(groups.get(permission.category) ?? []), permission]);
    }
    return Array.from(groups.entries());
  }, [permissionsQuery.data]);

  const columns = useMemo<ColumnDef<AdminRole, any>[]>(() => [
    { accessorKey: "name", header: "Role", cell: ({ row }) => <div><p className="font-medium">{row.original.name}</p><p className="mt-1 max-w-[360px] text-[10px] text-muted-foreground">{row.original.description || "No description"}</p></div> },
    { accessorKey: "is_system_role", header: "Type", cell: ({ row }) => row.original.is_system_role ? <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1 text-[10px] font-medium"><LockKeyhole className="size-3" />System</span> : <span className="rounded-full bg-primary/10 px-2.5 py-1 text-[10px] font-medium text-primary">Custom</span> },
    { accessorKey: "member_count", header: "Members", cell: ({ row }) => <Link className="inline-flex items-center gap-1.5 text-xs hover:text-primary" to={`/app/users?role_id=${row.original.id}`}><Users className="size-3.5" />{row.original.member_count} members</Link> },
    { id: "permissions", header: "Permissions", cell: ({ row }) => <span className="text-xs text-muted-foreground">{row.original.permission_keys.length} permissions</span> },
    { id: "actions", header: "Actions", cell: ({ row }) => <div className="flex gap-1">{row.original.is_system_role ? <span className="px-2 text-[10px] text-muted-foreground">Protected</span> : <><Button variant="outline" size="sm" onClick={() => openEdit(row.original)}>Edit</Button><Button variant="ghost" size="sm" className="text-destructive" onClick={() => { setFormError(null); setDeleting(row.original); }}>Delete</Button></>}</div> },
  ], []);

  return <div className="space-y-6">
    <PageHeader eyebrow="Administration" title="Roles & permissions" description="Review access levels and assign the smallest set of permissions each role needs." actions={<Button onClick={openCreate}><Plus className="size-4" />Create role</Button>} />
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">Organization roles</p><p className="mt-2 text-2xl font-semibold">{rolesQuery.data?.length ?? 0}</p></div>
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">System roles</p><p className="mt-2 text-2xl font-semibold">{rolesQuery.data?.filter((role) => role.is_system_role).length ?? 0}</p></div>
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">Permission catalog</p><p className="mt-2 text-2xl font-semibold">{permissionsQuery.data?.length ?? "—"}</p></div>
    </div>

    <Panel title="Roles" description="System roles stay protected. Custom roles can be edited and removed when unassigned." action={<div className="relative"><Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search roles" placeholder="Search roles" value={search} onChange={(event) => setSearch(event.target.value)} className="h-9 w-44 rounded-lg border bg-background pl-8 pr-3 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" /></div>}>
      {rolesQuery.isLoading ? <div className="p-10 text-center text-xs text-muted-foreground">Loading roles…</div> : rolesQuery.error ? <div className="p-5"><FormError>{rolesQuery.error instanceof Error ? rolesQuery.error.message : "Roles could not be loaded."}</FormError></div> : <DataTable columns={columns} data={visibleRoles} emptyTitle="No roles found" emptyDescription="Change the search or create a custom role." />}
    </Panel>

    <Panel title="Permission catalog" description="Grouped by module. Select a custom role above to change its permission set." action={<div className="relative"><Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search permissions" placeholder="Search permissions" value={permissionSearch} onChange={(event) => setPermissionSearch(event.target.value)} className="h-9 w-44 rounded-lg border bg-background pl-8 pr-3 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" /></div>}>
      {permissionsQuery.isLoading ? <div className="p-8 text-center text-xs text-muted-foreground">Loading permissions…</div> : permissionGroups.length ? <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">{permissionGroups.map(([category, permissions]) => <div key={category} className="rounded-xl border p-4"><h3 className="flex items-center gap-2 text-xs font-semibold"><ShieldCheck className="size-4 text-primary" />{category}</h3><ul className="mt-3 space-y-2">{permissions.map((permission) => <li key={permission.key} className="flex items-start gap-2 text-[10px]"><span className="mt-1 size-1.5 shrink-0 rounded-full bg-primary/60" /><div><p className="font-medium">{permission.key}</p><p className="mt-0.5 text-muted-foreground">{permission.description}</p></div></li>)}</ul></div>)}</div> : <EmptyState title="No permissions match" description="Try a broader permission search." />}
    </Panel>

    <Modal open={editorOpen} onClose={() => { setEditorOpen(false); setFormError(null); }} title={editing ? `Edit ${editing.name}` : "Create custom role"} description="Permission changes are checked by the server against your own access.">
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => { setFormError(null); saveMutation.mutate(values); })}>
        {formError && <FormError>{formError}</FormError>}
        <FormField label="Role name" {...form.register("name")} error={form.formState.errors.name?.message} />
        <div><label className="mb-1.5 block text-xs font-medium" htmlFor="role-description">Description</label><textarea id="role-description" rows={2} maxLength={2000} className="w-full rounded-lg border bg-background px-3 py-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" {...form.register("description")} /></div>
        <fieldset className="space-y-3"><legend className="text-xs font-semibold">Permissions</legend>{permissionGroups.map(([category, permissions]) => <div key={category} className="rounded-lg border p-3"><h3 className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">{category}</h3><div className="grid gap-2 sm:grid-cols-2">{permissions.map((permission) => <label key={permission.key} className="flex cursor-pointer items-start gap-2 text-[10px]"><input type="checkbox" checked={form.watch("permission_keys").includes(permission.key)} onChange={(event) => { const current = form.getValues("permission_keys"); form.setValue("permission_keys", event.target.checked ? [...current, permission.key] : current.filter((key) => key !== permission.key)); }} /><span><span className="font-medium">{permission.key}</span><span className="mt-0.5 block text-muted-foreground">{permission.description}</span></span></label>)}</div></div>)}</fieldset>
        <div className="flex justify-end gap-2 pt-2"><Button type="button" variant="outline" onClick={() => setEditorOpen(false)}>Cancel</Button><Button type="submit" disabled={saveMutation.isPending}>{saveMutation.isPending ? "Saving…" : editing ? "Save changes" : "Create role"}</Button></div>
      </form>
    </Modal>

    <Modal open={Boolean(deleting)} onClose={() => setDeleting(null)} title="Delete custom role" description={deleting ? `Delete ${deleting.name}? This cannot be undone.` : undefined}>
      {formError && <FormError>{formError}</FormError>}
      <p className="text-xs leading-5 text-muted-foreground">The server will prevent deletion while a member is assigned to this role.</p>
      <div className="mt-5 flex justify-end gap-2"><Button variant="outline" onClick={() => setDeleting(null)}>Cancel</Button><Button variant="destructive" disabled={deleteMutation.isPending || !deleting} onClick={() => deleting && deleteMutation.mutate(deleting)}>{deleteMutation.isPending ? "Deleting…" : "Delete role"}</Button></div>
    </Modal>
  </div>;
}
