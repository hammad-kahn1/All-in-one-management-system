import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { createColumnHelper } from "@tanstack/react-table";
import type { ColumnDef } from "@tanstack/react-table";
import { CalendarDays, Search, ShieldCheck } from "lucide-react";
import type { FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { DataTable, FormError, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import type { AuditEntry, AuditPage } from "@/services/adminApi";

const column = createColumnHelper<AuditEntry>();
const pageSize = 25;

export function AuditPageView() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const [searchDraft, setSearchDraft] = useState(params.get("search") ?? "");
  const [startDraft, setStartDraft] = useState(params.get("start")?.slice(0, 10) ?? "");
  const [endDraft, setEndDraft] = useState(params.get("end")?.slice(0, 10) ?? "");
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);

  const endpoint = useMemo(() => {
    const filters = new URLSearchParams({ offset: String(offset), limit: String(pageSize) });
    for (const key of ["search", "start", "end"]) {
      const value = params.get(key);
      if (value) filters.set(key, value);
    }
    return `/organizations/${organizationId}/audit-logs?${filters.toString()}`;
  }, [offset, organizationId, params]);
  const query = useQuery({
    queryKey: ["organization", organizationId, "audit", params.toString()],
    queryFn: () => request<AuditPage>(endpoint),
    enabled: Boolean(organizationId),
  });

  const applyFilters = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const next = new URLSearchParams();
    if (searchDraft.trim()) next.set("search", searchDraft.trim());
    if (startDraft) next.set("start", `${startDraft}T00:00:00Z`);
    if (endDraft) next.set("end", `${endDraft}T23:59:59Z`);
    setParams(next);
  };

  const columns = useMemo<ColumnDef<AuditEntry, any>[]>(() => [
    column.accessor("created_at", { header: "Time", cell: (info) => <time dateTime={info.getValue()} className="whitespace-nowrap text-[10px] text-muted-foreground">{new Date(info.getValue()).toLocaleString()}</time> }),
    column.accessor("user_name", { header: "User", cell: (info) => <span className="font-medium">{info.getValue() ?? "System"}</span> }),
    column.accessor("action", { header: "Action", cell: (info) => <span className="font-medium capitalize">{info.getValue().replaceAll(".", " ")}</span> }),
    column.display({ id: "entity", header: "Entity", cell: ({ row }) => <div><p className="font-medium">{row.original.entity_type}</p><p className="mt-0.5 max-w-48 truncate font-mono text-[9px] text-muted-foreground">{row.original.entity_id ?? "—"}</p></div> }),
    column.display({ id: "details", header: "Details", cell: ({ row }) => <details className="max-w-56"><summary className="cursor-pointer text-[10px] text-primary">View metadata</summary><pre className="mt-2 max-h-32 overflow-auto rounded-md bg-muted p-2 text-[9px]">{JSON.stringify(row.original.metadata, null, 2)}</pre>{row.original.ip_address && <p className="mt-1 text-[9px] text-muted-foreground">Source: {row.original.ip_address}</p>}</details> }),
  ], []);

  return <div className="space-y-6">
    <PageHeader eyebrow="Administration" title="Audit logs" description="Read-only history of organization administration actions." />
    <div className="flex items-start gap-3 rounded-xl border border-blue-500/20 bg-blue-500/5 p-4 text-xs"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-blue-600" /><p className="leading-5 text-muted-foreground">Audit entries are immutable in this interface. Filters are scoped to the currently selected organization.</p></div>
    <Panel title="Organization activity" description="Search by user or action and narrow the time window.">
      <form onSubmit={applyFilters} className="grid gap-2 border-b p-4 md:grid-cols-[minmax(180px,1fr)_160px_160px_auto]">
        <div className="relative"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search audit events" placeholder="Search user, action, or entity" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} className="h-10 w-full rounded-lg border bg-background pl-9 pr-3 text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring" /></div>
        <div className="relative"><CalendarDays className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><input aria-label="Start date" type="date" value={startDraft} onChange={(event) => setStartDraft(event.target.value)} className="h-10 w-full rounded-lg border bg-background pl-9 pr-2 text-xs" /></div>
        <div className="relative"><CalendarDays className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><input aria-label="End date" type="date" value={endDraft} onChange={(event) => setEndDraft(event.target.value)} className="h-10 w-full rounded-lg border bg-background pl-9 pr-2 text-xs" /></div>
        <Button variant="outline" type="submit" className="h-10"><Search className="size-4" />Filter</Button>
      </form>
      {query.isLoading ? <div className="p-10 text-center text-xs text-muted-foreground">Loading audit records…</div> : query.error ? <div className="p-5"><FormError>{query.error instanceof Error ? query.error.message : "Audit records could not be loaded."}</FormError></div> : <DataTable columns={columns} data={query.data?.items ?? []} emptyTitle="No audit records found" emptyDescription="Administrative changes will appear here as your organization is managed." />}
      {query.data && <div className="flex items-center justify-between border-t px-5 py-3 text-[11px] text-muted-foreground"><span>{query.data.total ? `${offset + 1}–${Math.min(offset + pageSize, query.data.total)} of ${query.data.total}` : "0 records"}</span><div className="flex gap-2"><Button variant="outline" size="sm" disabled={offset <= 0} onClick={() => setParams((previous) => { const next = new URLSearchParams(previous); next.set("offset", String(Math.max(0, offset - pageSize))); return next; })}>Previous</Button><Button variant="outline" size="sm" disabled={offset + pageSize >= query.data.total} onClick={() => setParams((previous) => { const next = new URLSearchParams(previous); next.set("offset", String(offset + pageSize)); return next; })}>Next</Button></div></div>}
    </Panel>
  </div>;
}
