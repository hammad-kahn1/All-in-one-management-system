import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Pencil, Plus, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { FormError, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { CRMCategory, CRMKind } from "@/services/crmApi";

export function CRMCategoriesPage({ kind }: { kind: CRMKind }) {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<CRMCategory | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const base = `/${kind}`;
  const title = kind === "customers" ? "Customer categories" : "Supplier categories";
  const canCreate = hasPermission(`${kind === "customers" ? "customers" : "suppliers"}.create`, organizationId ?? undefined);
  const canUpdate = hasPermission(`${kind === "customers" ? "customers" : "suppliers"}.update`, organizationId ?? undefined);
  const query = useQuery({ queryKey: ["crm", kind, "categories", organizationId], queryFn: () => request<CRMCategory[]>(`${base}/categories?organization_id=${organizationId}`), enabled: Boolean(organizationId) });
  const save = useMutation({
    mutationFn: () => request<CRMCategory>(`${base}/categories${editing ? `/${editing.id}` : ""}?organization_id=${organizationId}`, { method: editing ? "PUT" : "POST", body: JSON.stringify({ name, description: description || null }) }),
    onSuccess: async () => { setEditing(null); setName(""); setDescription(""); setError(null); setModalOpen(false); await queryClient.invalidateQueries({ queryKey: ["crm", kind, "categories", organizationId] }); },
    onError: (e) => setError(e instanceof Error ? e.message : "Category could not be saved."),
  });
  const remove = useMutation({
    mutationFn: (item: CRMCategory) => request<void>(`${base}/categories/${item.id}?organization_id=${organizationId}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["crm", kind, "categories", organizationId] }),
    onError: (e) => setError(e instanceof Error ? e.message : "Category could not be removed."),
  });
  return <div className="space-y-6">
    <Link to={`/app/${kind}`} className="inline-flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Back to {kind}</Link>
    <PageHeader eyebrow="Organization setup" title={title} description="Categories help your team consistently organize CRM records." actions={canCreate && <Button onClick={() => { setEditing(null); setName(""); setDescription(""); setError(null); setModalOpen(true); }}><Plus className="size-4" />New category</Button>} />
    {error && <FormError>{error}</FormError>}
    <Panel title="Categories" description="Categories belong to this organization and are not shared with other workspaces.">
      {query.isLoading ? <div className="h-40 animate-pulse bg-muted" /> : query.error ? <div className="p-4"><FormError>{query.error instanceof Error ? query.error.message : "Categories could not be loaded."}</FormError></div> : query.data?.length ? <ul className="divide-y">{query.data.map((item) => <li key={item.id} className="flex items-center gap-3 p-4"><div className="min-w-0 flex-1"><p className="text-sm font-medium">{item.name}</p><p className="mt-1 text-xs text-muted-foreground">{item.description || "No description"}</p></div>{canUpdate && <><Button variant="ghost" size="icon" aria-label={`Edit ${item.name}`} onClick={() => { setEditing(item); setName(item.name); setDescription(item.description ?? ""); setError(null); setModalOpen(true); }}><Pencil className="size-4" /></Button><Button variant="ghost" size="icon" aria-label={`Delete ${item.name}`} onClick={() => { if (window.confirm(`Delete ${item.name}? Records using it cannot be deleted.`)) remove.mutate(item); }}><Trash2 className="size-4 text-destructive" /></Button></>}</li>)}</ul> : <div className="p-10 text-center text-xs text-muted-foreground">No categories have been created.</div>}
    </Panel>
    <Modal open={modalOpen} onClose={() => { setEditing(null); setName(""); setDescription(""); setModalOpen(false); }} title={editing ? "Edit category" : "New category"}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
        {save.error && <FormError>{save.error instanceof Error ? save.error.message : "Could not save."}</FormError>}
        <label className="block text-xs">Name<input required maxLength={100} className="mt-1 h-10 w-full rounded-lg border bg-background px-3" value={name} onChange={(event) => setName(event.target.value)} /></label>
        <label className="block text-xs">Description<textarea maxLength={500} rows={3} className="mt-1 w-full rounded-lg border bg-background px-3 py-2" value={description} onChange={(event) => setDescription(event.target.value)} /></label>
        <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => { setEditing(null); setName(""); setModalOpen(false); }}>Cancel</Button><Button type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save category"}</Button></div>
      </form>
    </Modal>
  </div>;
}
