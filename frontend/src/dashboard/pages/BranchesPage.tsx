import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import type { ColumnDef } from "@tanstack/react-table";
import { zodResolver } from "@hookform/resolvers/zod";
import { Building2, MapPin, Plus } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/auth/FormField";
import { DataTable, FormError, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { Branch } from "@/services/adminApi";

const schema = z.object({
  name: z.string().trim().min(2).max(200),
  code: z.string().trim().regex(/^[A-Za-z0-9_-]{2,40}$/, "Use 2–40 letters, numbers, underscores, or hyphens."),
  address: z.string().max(500),
  phone: z.string().max(40),
  is_active: z.boolean(),
});
type FormValues = z.infer<typeof schema>;
const column = createColumnHelper<Branch>();

export function BranchesPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const client = useQueryClient();
  const [editing, setEditing] = useState<Branch | null>(null);
  const [open, setOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const branchesQuery = useQuery({
    queryKey: ["organization", organizationId, "branches"],
    queryFn: () => request<Branch[]>(`/organizations/${organizationId}/branches`),
    enabled: Boolean(organizationId),
  });
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { name: "", code: "", address: "", phone: "", is_active: true } });

  const save = useMutation({
    mutationFn: (values: FormValues) => request<Branch>(
      `/organizations/${organizationId}/branches${editing ? `/${editing.id}` : ""}`,
      { method: editing ? "PATCH" : "POST", body: JSON.stringify({ ...values, code: values.code.toUpperCase(), address: values.address || null, phone: values.phone || null }) },
    ),
    onSuccess: async () => {
      setOpen(false);
      setFormError(null);
      await client.invalidateQueries({ queryKey: ["organization", organizationId, "branches"] });
      await client.invalidateQueries({ queryKey: ["workspace", organizationId, "branches"] });
    },
    onError: (error) => setFormError(error instanceof Error ? error.message : "Branch could not be saved."),
  });

  function createBranch() {
    setEditing(null);
    setFormError(null);
    form.reset({ name: "", code: "", address: "", phone: "", is_active: true });
    setOpen(true);
  }

  function editBranch(branch: Branch, isActive = branch.is_active) {
    setEditing(branch);
    setFormError(null);
    form.reset({ name: branch.name, code: branch.code, address: branch.address ?? "", phone: branch.phone ?? "", is_active: isActive });
    setOpen(true);
  }

  const columns = useMemo<ColumnDef<Branch, any>[]>(() => [
    column.accessor("name", { header: "Branch", cell: (info) => <div className="flex items-center gap-3"><span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"><Building2 className="size-4" /></span><div><p className="font-medium">{info.getValue()}</p><p className="text-[10px] text-muted-foreground">{info.row.original.code}</p></div></div> }),
    column.accessor("address", { header: "Address", cell: (info) => info.getValue() ? <span className="inline-flex items-center gap-1.5 text-muted-foreground"><MapPin className="size-3.5" />{info.getValue()}</span> : <span className="text-muted-foreground">Not provided</span> }),
    column.accessor("phone", { header: "Phone", cell: (info) => info.getValue() || <span className="text-muted-foreground">Not provided</span> }),
    column.accessor("is_active", { header: "Status", cell: (info) => <StatusBadge value={info.getValue() ? "active" : "inactive"} /> }),
    column.display({ id: "actions", header: "Actions", cell: ({ row }) => <div className="flex gap-2"><Button size="sm" variant="outline" onClick={() => editBranch(row.original)}>Edit</Button>{row.original.is_active ? <Button size="sm" variant="ghost" className="text-amber-700" onClick={() => editBranch(row.original, false)}>Deactivate</Button> : <Button size="sm" variant="ghost" onClick={() => editBranch(row.original, true)}>Activate</Button>}</div> }),
  ], []);

  return <div className="space-y-6">
    <PageHeader eyebrow="Settings" title="Branches" description="Maintain organization locations and control which branches are available for role assignments." actions={<Button onClick={createBranch}><Plus className="size-4" />Add branch</Button>} />
    <div className="grid gap-3 sm:grid-cols-3">
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">All branches</p><p className="mt-2 text-2xl font-semibold">{branchesQuery.data?.length ?? 0}</p></div>
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">Active branches</p><p className="mt-2 text-2xl font-semibold">{branchesQuery.data?.filter((branch) => branch.is_active).length ?? 0}</p></div>
      <div className="rounded-xl border bg-card p-4 shadow-sm"><p className="text-xs text-muted-foreground">Role access</p><p className="mt-2 text-sm font-medium">Managed by member roles</p></div>
    </div>
    <Panel title="Organization locations" description="Inactive branches remain in records but cannot be selected for new access assignments.">
      {branchesQuery.isLoading ? <div className="p-10 text-center text-xs text-muted-foreground">Loading branches…</div> : branchesQuery.error ? <div className="p-5"><FormError>{branchesQuery.error instanceof Error ? branchesQuery.error.message : "Branches could not be loaded."}</FormError></div> : <DataTable columns={columns} data={branchesQuery.data ?? []} emptyTitle="No branches configured" emptyDescription="Add a branch to organize your organization's user access." />}
    </Panel>
    <Modal open={open} onClose={() => { setOpen(false); setFormError(null); }} title={editing ? `Edit ${editing.name}` : "Add a branch"} description="Branch codes are unique within this organization.">
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => { setFormError(null); save.mutate(values); })}>
        {formError && <FormError>{formError}</FormError>}
        <div className="grid gap-4 sm:grid-cols-2"><FormField label="Branch name" {...form.register("name")} error={form.formState.errors.name?.message} /><FormField label="Branch code" className="uppercase" {...form.register("code")} error={form.formState.errors.code?.message} /></div>
        <FormField label="Phone" type="tel" {...form.register("phone")} error={form.formState.errors.phone?.message} />
        <div><label htmlFor="branch-address" className="mb-1.5 block text-xs font-medium">Address</label><textarea id="branch-address" rows={3} className="w-full rounded-lg border bg-background px-3 py-2 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" {...form.register("address")} /></div>
        {editing && <label className="flex items-center gap-2 text-xs"><input type="checkbox" {...form.register("is_active")} />Branch is active</label>}
        <div className="flex justify-end gap-2 pt-2"><Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : editing ? "Save branch" : "Create branch"}</Button></div>
      </form>
    </Modal>
  </div>;
}
