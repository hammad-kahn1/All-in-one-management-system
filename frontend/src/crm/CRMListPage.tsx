import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable } from "@tanstack/react-table";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { Archive, Download, FileUp, Plus, Search, Tags, Users } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { EmptyState, FormError, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Modal } from "@/dashboard/components/Modal";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { CRMCategory, CRMKind, CRMPage, CRMRecord } from "@/services/crmApi";

const helper = createColumnHelper<CRMRecord>();

export function CRMListPage({ kind }: { kind: CRMKind }) {
  const { request, download, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [searchValue, setSearchValue] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [archived, setArchived] = useState(false);
  const [offset, setOffset] = useState(0);
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const [archiveTarget, setArchiveTarget] = useState<CRMRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const base = `/${kind}`;
  const query = new URLSearchParams({ organization_id: organizationId ?? "", offset: String(offset), limit: "20", sort: sorting[0]?.id ?? "created_at", order: sorting[0]?.desc ? "desc" : "asc" });
  if (searchValue) query.set("search", searchValue);
  if (status) query.set("status", status);
  if (category) query.set("category_id", category);
  if (archived) query.set("include_archived", "true");
  const readPermission = `${kind === "customers" ? "customers" : "suppliers"}.read`;
  const writePermission = `${kind === "customers" ? "customers" : "suppliers"}.create`;
  const updatePermission = `${kind === "customers" ? "customers" : "suppliers"}.update`;
  const deletePermission = `${kind === "customers" ? "customers" : "suppliers"}.delete`;
  const canCreate = hasPermission(writePermission, organizationId ?? undefined);
  const canUpdate = hasPermission(updatePermission, organizationId ?? undefined);
  const canArchive = hasPermission(deletePermission, organizationId ?? undefined);
  const dataQuery = useQuery({
    queryKey: ["crm", kind, organizationId, query.toString()],
    queryFn: () => request<CRMPage>(`${base}?${query.toString()}`),
    enabled: Boolean(organizationId && hasPermission(readPermission, organizationId)),
  });
  const categoriesQuery = useQuery({
    queryKey: ["crm", kind, "categories", organizationId],
    queryFn: () => request<CRMCategory[]>(`${base}/categories?organization_id=${organizationId}`),
    enabled: Boolean(organizationId && hasPermission(readPermission, organizationId)),
    staleTime: 60_000,
  });
  const archiveMutation = useMutation({
    mutationFn: (record: CRMRecord) => request<void>(`${base}/${record.id}?organization_id=${organizationId}`, { method: "DELETE" }),
    onSuccess: async () => { setArchiveTarget(null); setError(null); await client.invalidateQueries({ queryKey: ["crm", kind, organizationId] }); },
    onError: (e) => setError(e instanceof Error ? e.message : "The record could not be archived."),
  });
  const restoreMutation = useMutation({
    mutationFn: (record: CRMRecord) => request<void>(`${base}/${record.id}/restore?organization_id=${organizationId}`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["crm", kind, organizationId] }),
    onError: (e) => setError(e instanceof Error ? e.message : "The record could not be restored."),
  });
  const columns = useMemo<ColumnDef<CRMRecord, any>[]>(() => [
    helper.accessor("code", { header: "Code", cell: (info) => <span className="font-mono text-[11px] font-semibold text-primary">{info.getValue()}</span> }),
    helper.display({ id: "name", header: kind === "customers" ? "Customer" : "Supplier", cell: ({ row }) => <div className="min-w-[170px]"><Link className="font-medium hover:text-primary" to={`/app/${kind}/${row.original.id}`}>{row.original.customer_type === "individual" ? row.original.full_name : row.original.company_name}</Link>{row.original.customer_type === "individual" && <p className="mt-0.5 text-[10px] text-muted-foreground">Individual</p>}</div> }),
    helper.accessor("email", { header: "Email", cell: (info) => info.getValue() || <span className="text-muted-foreground">—</span> }),
    helper.accessor("phone", { header: "Phone", cell: (info) => info.getValue() || <span className="text-muted-foreground">—</span> }),
    helper.display({ id: "category", header: "Category", cell: ({ row }) => categoriesQuery.data?.find((item) => item.id === row.original.category_id)?.name ?? <span className="text-muted-foreground">Uncategorized</span> }),
    helper.accessor("status", { header: "Status", cell: (info) => <StatusBadge value={info.row.original.archived_at ? "archived" : info.getValue()} /> }),
    helper.accessor("created_at", { header: "Created", cell: (info) => new Date(info.getValue()).toLocaleDateString() }),
    helper.display({ id: "actions", header: "Actions", cell: ({ row }) => <div className="flex items-center gap-1">
      <Link className="rounded-md px-2 py-1.5 text-[11px] hover:bg-muted" to={`/app/${kind}/${row.original.id}`}>View</Link>
      {canUpdate && <Link className="rounded-md px-2 py-1.5 text-[11px] hover:bg-muted" to={`/app/${kind}/${row.original.id}/edit`}>Edit</Link>}
      {row.original.archived_at ? canUpdate && <Button variant="ghost" size="sm" onClick={() => restoreMutation.mutate(row.original)}>Restore</Button> : canArchive && <Button variant="ghost" size="icon" aria-label="Archive record" title="Archive record" onClick={() => setArchiveTarget(row.original)}><Archive className="size-4" /></Button>}
    </div> }),
  ], [canArchive, canUpdate, categoriesQuery.data, kind, restoreMutation]);
  const table = useReactTable({ data: dataQuery.data?.items ?? [], columns, state: { sorting }, onSortingChange: setSorting, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), manualSorting: true });

  async function importFile(file?: File) {
    if (!file || !organizationId) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const result = await request<{ imported: number; rejected: number; errors: string[] }>(`${base}/import?organization_id=${organizationId}`, { method: "POST", body: form });
      setError(null);
      setFeedback(result.rejected ? `${result.imported} imported; ${result.rejected} rejected. ${result.errors.slice(0, 2).join(" · ")}` : `${result.imported} records imported.`);
      await client.invalidateQueries({ queryKey: ["crm", kind, organizationId] });
    } catch (e) { setFeedback(null); setError(e instanceof Error ? e.message : "Import could not be completed."); }
  }

  const title = kind === "customers" ? "Customers" : "Suppliers";
  if (dataQuery.error && (dataQuery.error as { status?: number }).status === 403) return <EmptyState title="Access restricted" description={`Your organization role does not include ${kind} access.`} />;
  return <div className="space-y-6">
    <PageHeader eyebrow="Business relationships" title={title} description={kind === "customers" ? "Keep customer profiles, contacts, and communication history organized." : "Manage supplier profiles, contacts, and operational notes."} actions={<div className="flex flex-wrap gap-2">
      <Button variant="outline" onClick={() => navigate(`/app/${kind}/categories`)}><Tags className="size-4" />Categories</Button>
      {hasPermission(`${kind}.export`, organizationId ?? undefined) && <><Button variant="outline" onClick={() => void download(`${base}/export?organization_id=${organizationId}&format=csv`, `${kind}.csv`)}><Download className="size-4" />CSV</Button><Button variant="outline" onClick={() => void download(`${base}/export?organization_id=${organizationId}&format=xlsx`, `${kind}.xlsx`)}>Excel</Button></>}
      {hasPermission(`${kind}.import`, organizationId ?? undefined) && <label className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border px-3 text-xs font-medium hover:bg-muted"><FileUp className="size-4" />Import CSV<input className="sr-only" type="file" accept=".csv,text/csv" onChange={(event) => { void importFile(event.target.files?.[0]); event.currentTarget.value = ""; }} /></label>}
      {canCreate && <Button onClick={() => navigate(`/app/${kind}/new`)}><Plus className="size-4" />Add {kind === "customers" ? "customer" : "supplier"}</Button>}
    </div>} />
    {error && <FormError>{error}</FormError>}
    {feedback && <p role="status" className="rounded-lg border border-emerald-600/20 bg-emerald-500/5 px-3 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">{feedback}</p>}
    <Panel>
      <form className="flex flex-col gap-2 border-b p-4 lg:flex-row" onSubmit={(event) => { event.preventDefault(); setSearchValue(search.trim()); setOffset(0); }}>
        <div className="relative min-w-0 flex-1"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label={`Search ${kind}`} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name, code, email, or tax ID" className="h-10 w-full rounded-lg border bg-background pl-9 pr-3 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" /></div>
        <select aria-label="Filter by status" value={status} onChange={(event) => { setStatus(event.target.value); setOffset(0); }} className="h-10 rounded-lg border bg-background px-3 text-xs"><option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select>
        <select aria-label="Filter by category" value={category} onChange={(event) => { setCategory(event.target.value); setOffset(0); }} className="h-10 rounded-lg border bg-background px-3 text-xs"><option value="">All categories</option>{categoriesQuery.data?.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select>
        <Button type="submit" variant="outline" className="h-10"><Search className="size-4" />Search</Button>
        <Button type="button" variant={archived ? "default" : "outline"} className="h-10" onClick={() => { setArchived(!archived); setOffset(0); }}>{archived ? "Including archived" : "Show archived"}</Button>
      </form>
      {dataQuery.isLoading ? <div className="space-y-3 p-5">{Array.from({ length: 5 }, (_, index) => <div key={index} className="h-10 animate-pulse rounded bg-muted" />)}</div> : dataQuery.error ? <div className="p-5"><FormError>{dataQuery.error instanceof Error ? dataQuery.error.message : "Could not load records."}</FormError></div> : !(dataQuery.data?.items.length) ? <EmptyState title={`No ${kind} found`} description="Change the filters or add a new business relationship." icon={<Users className="size-5" />} /> : <div className="overflow-x-auto"><table className="w-full min-w-[900px] text-left text-xs"><thead className="bg-muted/40 text-[10px] uppercase tracking-wider text-muted-foreground"><tr>{table.getHeaderGroups()[0].headers.map((header) => <th key={header.id} className="px-5 py-3"><button className={header.column.getCanSort() ? "cursor-pointer" : ""} onClick={header.column.getToggleSortingHandler()}>{header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}{({ asc: " ↑", desc: " ↓" } as Record<string, string>)[header.column.getIsSorted() as string] ?? ""}</button></th>)}</tr></thead><tbody className="divide-y">{table.getRowModel().rows.map((row) => <tr key={row.id} className="hover:bg-muted/25">{row.getVisibleCells().map((cell) => <td key={cell.id} className="px-5 py-3.5">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>)}</tr>)}</tbody></table></div>}
      {dataQuery.data && <div className="flex items-center justify-between border-t px-5 py-3 text-[11px] text-muted-foreground"><span>{dataQuery.data.total ? `${offset + 1}–${Math.min(offset + 20, dataQuery.data.total)} of ${dataQuery.data.total}` : "0 records"}</span><div className="flex gap-2"><Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous</Button><Button variant="outline" size="sm" disabled={offset + 20 >= dataQuery.data.total} onClick={() => setOffset(offset + 20)}>Next</Button></div></div>}
    </Panel>
    <Modal open={Boolean(archiveTarget)} onClose={() => setArchiveTarget(null)} title={`Archive ${kind === "customers" ? "customer" : "supplier"}?`} description={archiveTarget ? `Archive ${archiveTarget.company_name ?? archiveTarget.full_name}? The record remains available for future transactions and can be restored.` : undefined}>
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={() => setArchiveTarget(null)}>Cancel</Button><Button variant="destructive" disabled={archiveMutation.isPending} onClick={() => archiveTarget && archiveMutation.mutate(archiveTarget)}>Archive</Button></div>
    </Modal>
  </div>;
}
