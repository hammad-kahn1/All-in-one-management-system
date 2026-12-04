import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Download, Plus, RefreshCw } from "lucide-react";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";

type Row = Record<string, any>;

const today = () => new Date().toISOString().slice(0, 10);
const monthStart = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0, 10); };
const money = (value: unknown, currency = "USD") =>
  `${currency} ${Number(value ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const qs = (org: string, extra?: Record<string, string | null | undefined>) => {
  const params = new URLSearchParams({ organization_id: org });
  Object.entries(extra ?? {}).forEach(([key, value]) => { if (value) params.set(key, value); });
  return params.toString();
};
const errorText = (error: unknown) => error instanceof Error ? error.message : "Request failed.";
const csvName = (name: string) => `${name}-${today()}.csv`;

function Field({ label, value, onChange, required = false, type = "text" }: { label: string; value: string; onChange: (value: string) => void; required?: boolean; type?: string }) {
  return <label className="text-xs font-medium">{label}<input className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" type={type} value={value} onChange={(event) => onChange(event.target.value)} required={required} min={type === "number" ? "0" : undefined} step={type === "number" ? "any" : undefined} /></label>;
}

function SelectField({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: Array<string | [string, string]> }) {
  return <label className="text-xs font-medium">{label}<select className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" value={value} onChange={(event) => onChange(event.target.value)}>{options.map((option) => { const [optionValue, optionLabel] = Array.isArray(option) ? option : [option, option]; return <option key={optionValue} value={optionValue}>{optionLabel}</option>; })}</select></label>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-lg border bg-muted/10 p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-lg font-semibold">{value}</p></div>;
}

function TableShell({ headers, children, empty }: { headers: string[]; children: React.ReactNode; empty?: string }) {
  return <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{headers.map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{children}{empty && <tr><td className="px-4 py-8 text-center text-muted-foreground" colSpan={headers.length}>{empty}</td></tr>}</tbody></table></div>;
}

function AgeingTable({ rows, currencyKey = "currency", empty }: { rows: Row[]; currencyKey?: string; empty: string }) {
  return <TableShell headers={["Party", "Document", "Due", "Total", "Paid", "Outstanding", "Days", "Bucket"]} empty={empty}>
    {rows.map((row) => <tr key={row.invoice_id ?? row.bill_id}>
      <td className="px-4 py-3">{row.customer_name ?? row.supplier_name ?? "—"}</td>
      <td className="px-4 py-3"><span className="font-medium">{row.number}</span>{row.supplier_invoice_number && <span className="block text-[11px] text-muted-foreground">{row.supplier_invoice_number}</span>}</td>
      <td className="px-4 py-3">{row.due_date ?? row.issue_date}</td>
      <td className="px-4 py-3">{money(row.invoice_total ?? row.bill_total, row[currencyKey])}</td>
      <td className="px-4 py-3">{money(row.paid_amount, row[currencyKey])}</td>
      <td className="px-4 py-3 font-medium">{money(row.outstanding, row[currencyKey])}</td>
      <td className="px-4 py-3">{row.days_overdue}</td>
      <td className="px-4 py-3 capitalize">{row.bucket}</td>
    </tr>)}
  </TableShell>;
}

function usePager(rows: Row[]) {
  const [page, setPage] = useState(1);
  const size = 25;
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const current = rows.slice((page - 1) * size, page * size);
  return { page: Math.min(page, pages), setPage, pages, current, total: rows.length };
}

function Pager({ pager }: { pager: ReturnType<typeof usePager> }) {
  if (pager.pages <= 1) return null;
  return <div className="flex items-center justify-between border-t px-4 py-3 text-xs text-muted-foreground"><span>{pager.total} rows</span><div className="flex items-center gap-2"><Button size="sm" variant="outline" onClick={() => pager.setPage(Math.max(1, pager.page - 1))} disabled={pager.page === 1}>Previous</Button><span>Page {pager.page} of {pager.pages}</span><Button size="sm" variant="outline" onClick={() => pager.setPage(Math.min(pager.pages, pager.page + 1))} disabled={pager.page === pager.pages}>Next</Button></div></div>;
}

export function ReceivablesPage() {
  const { request, download, hasPermission } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [asOf, setAsOf] = useState(today());
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<"outstanding" | "days_overdue" | "customer_name">("outstanding");
  const canManage = Boolean(organizationId && hasPermission("accounting.receivables.manage", organizationId));
  const report = useQuery({
    queryKey: ["accounting", "receivables", org, branchId, asOf],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/receivables/aging?${qs(org, { branch_id: branchId, as_of: asOf })}`),
  });
  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return [...((report.data?.rows ?? []) as Row[])]
      .filter((row) => !term || String(row.customer_name ?? "").toLowerCase().includes(term) || String(row.number ?? "").toLowerCase().includes(term))
      .sort((a, b) => sortKey === "customer_name" ? String(a.customer_name).localeCompare(String(b.customer_name)) : Number(b[sortKey]) - Number(a[sortKey]));
  }, [report.data, search, sortKey]);
  const pager = usePager(rows);
  const buckets = report.data?.bucket_totals ?? {};
  return <>
    <PageHeader eyebrow="Accounting" title="Accounts receivable" description="Open customer invoices, ageing, partial payments, and credit notes."
      actions={<div className="flex gap-2"><Button variant="outline" onClick={() => void download(`/accounting/receivables/aging?${qs(org, { branch_id: branchId, as_of: asOf, format: "csv" })}`, csvName("ar-aging"))} disabled={!org || !canManage}><Download className="mr-2 size-4" />CSV</Button><Link className="inline-flex h-10 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">Reports</Link></div>} />
    <div className="mb-4 grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
      <Panel className="p-4"><Field label="As of" type="date" value={asOf} onChange={setAsOf} /></Panel>
      {["current", "1-30", "31-60", "61-90", "90+"].map((bucket) => <Metric key={bucket} label={`${bucket} days`} value={money(buckets[bucket], report.data?.rows?.[0]?.currency)} />)}
    </div>
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="Search" value={search} onChange={setSearch} /><SelectField label="Sort" value={sortKey} onChange={(value) => setSortKey(value as typeof sortKey)} options={[["outstanding", "Outstanding"], ["days_overdue", "Days overdue"], ["customer_name", "Customer"]]} /><span className="pb-2 text-xs text-muted-foreground">Total outstanding {money(report.data?.total_outstanding)}</span></div></Panel>
    {report.isError && <p role="alert" className="mb-3 text-sm text-destructive">Could not load receivables.</p>}
    <Panel className="overflow-hidden">{report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <><AgeingTable rows={pager.current} empty="No outstanding customer invoices." /><Pager pager={pager} /></>}</Panel>
    <Panel title="Customer balances" className="mt-4 overflow-hidden">
      <TableShell headers={["Customer", "Invoices", "Current", "1-30", "31-60", "61-90", "90+", "Outstanding"]} empty="No customer balances.">
        {((report.data?.customers ?? []) as Row[]).map((row) => <tr key={row.customer_id}>
          <td className="px-4 py-3">{row.customer_name}</td><td className="px-4 py-3">{row.invoice_count}</td>
          {["current", "1-30", "31-60", "61-90", "90+"].map((bucket) => <td key={bucket} className="px-4 py-3">{money(row.buckets?.[bucket], row.currency)}</td>)}
          <td className="px-4 py-3 font-medium">{money(row.outstanding, row.currency)}</td>
        </tr>)}
      </TableShell>
    </Panel>
  </>;
}

export function PayablesPage() {
  const { request, download, hasPermission } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [asOf, setAsOf] = useState(today());
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<"outstanding" | "days_overdue" | "supplier_name">("outstanding");
  const canManage = Boolean(organizationId && hasPermission("accounting.payables.manage", organizationId));
  const report = useQuery({
    queryKey: ["accounting", "payables", org, branchId, asOf],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/payables/aging?${qs(org, { branch_id: branchId, as_of: asOf })}`),
  });
  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return [...((report.data?.rows ?? []) as Row[])]
      .filter((row) => !term || String(row.supplier_name ?? "").toLowerCase().includes(term) || String(row.number ?? "").toLowerCase().includes(term))
      .sort((a, b) => sortKey === "supplier_name" ? String(a.supplier_name).localeCompare(String(b.supplier_name)) : Number(b[sortKey]) - Number(a[sortKey]));
  }, [report.data, search, sortKey]);
  const pager = usePager(rows);
  const buckets = report.data?.bucket_totals ?? {};
  return <>
    <PageHeader eyebrow="Accounting" title="Accounts payable" description="Open supplier bills, ageing, partial payments, and outstanding balances."
      actions={<div className="flex gap-2"><Button variant="outline" onClick={() => void download(`/accounting/payables/aging?${qs(org, { branch_id: branchId, as_of: asOf, format: "csv" })}`, csvName("ap-aging"))} disabled={!org || !canManage}><Download className="mr-2 size-4" />CSV</Button><Link className="inline-flex h-10 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">Reports</Link></div>} />
    <div className="mb-4 grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
      <Panel className="p-4"><Field label="As of" type="date" value={asOf} onChange={setAsOf} /></Panel>
      {["current", "1-30", "31-60", "61-90", "90+"].map((bucket) => <Metric key={bucket} label={`${bucket} days`} value={money(buckets[bucket], report.data?.rows?.[0]?.currency)} />)}
    </div>
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="Search" value={search} onChange={setSearch} /><SelectField label="Sort" value={sortKey} onChange={(value) => setSortKey(value as typeof sortKey)} options={[["outstanding", "Outstanding"], ["days_overdue", "Days overdue"], ["supplier_name", "Supplier"]]} /><span className="pb-2 text-xs text-muted-foreground">Total outstanding {money(report.data?.total_outstanding)}</span></div></Panel>
    {report.isError && <p role="alert" className="mb-3 text-sm text-destructive">Could not load payables.</p>}
    <Panel className="overflow-hidden">{report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <><AgeingTable rows={pager.current} empty="No outstanding supplier bills." /><Pager pager={pager} /></>}</Panel>
    <Panel title="Supplier balances" className="mt-4 overflow-hidden">
      <TableShell headers={["Supplier", "Bills", "Current", "1-30", "31-60", "61-90", "90+", "Outstanding"]} empty="No supplier balances.">
        {((report.data?.suppliers ?? []) as Row[]).map((row) => <tr key={row.supplier_id}>
          <td className="px-4 py-3">{row.supplier_name}</td><td className="px-4 py-3">{row.bill_count}</td>
          {["current", "1-30", "31-60", "61-90", "90+"].map((bucket) => <td key={bucket} className="px-4 py-3">{money(row.buckets?.[bucket], row.currency)}</td>)}
          <td className="px-4 py-3 font-medium">{money(row.outstanding, row.currency)}</td>
        </tr>)}
      </TableShell>
    </Panel>
  </>;
}

export function TaxPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [message, setMessage] = useState("");
  const [category, setCategory] = useState({ code: "", name: "", description: "" });
  const [rate, setRate] = useState({ code: "", name: "", rate: "", tax_category_id: "", jurisdiction: "", is_inclusive_default: false });
  const canManage = Boolean(organizationId && hasPermission("accounting.tax.manage", organizationId));
  const categories = useQuery({ queryKey: ["accounting", "tax-categories", org], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/tax-categories?${qs(org)}`) });
  const rates = useQuery({ queryKey: ["accounting", "tax-rates", org], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/tax-rates?${qs(org)}`) });
  const createCategory = useMutation({
    mutationFn: () => request<Row>(`/accounting/tax-categories?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...category, description: category.description || null }) }),
    onSuccess: async () => { setMessage("Tax category created."); setCategory({ code: "", name: "", description: "" }); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const createRate = useMutation({
    mutationFn: () => request<Row>(`/accounting/tax-rates?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...rate, rate: Number(rate.rate), tax_category_id: rate.tax_category_id || null, jurisdiction: rate.jurisdiction || null }) }),
    onSuccess: async () => { setMessage("Tax rate created."); setRate({ code: "", name: "", rate: "", tax_category_id: "", jurisdiction: "", is_inclusive_default: false }); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  return <>
    <PageHeader eyebrow="Accounting" title="Tax management" description="Organization-defined tax categories, rates, inclusive defaults, and tax reporting." actions={<Link className="inline-flex h-10 items-center rounded-md border px-4 text-sm" to="/app/accounting/tax-summary">Tax summary</Link>} />
    {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="Tax categories" className="overflow-hidden">
        <form className="grid gap-3 p-4 sm:grid-cols-3" onSubmit={(event) => { event.preventDefault(); createCategory.mutate(); }}>
          <Field label="Code" value={category.code} onChange={(value) => setCategory((current) => ({ ...current, code: value }))} required />
          <Field label="Name" value={category.name} onChange={(value) => setCategory((current) => ({ ...current, name: value }))} required />
          <div className="flex items-end"><Button className="w-full" disabled={!canManage || createCategory.isPending}><Plus className="mr-2 size-4" />Add</Button></div>
        </form>
        <TableShell headers={["Code", "Name", "Status"]} empty="No tax categories configured.">
          {((categories.data?.items ?? []) as Row[]).map((row) => <tr key={row.id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3">{row.is_active ? "Active" : "Inactive"}</td></tr>)}
        </TableShell>
      </Panel>
      <Panel title="Tax rates" className="overflow-hidden">
        <form className="grid gap-3 p-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); createRate.mutate(); }}>
          <Field label="Code" value={rate.code} onChange={(value) => setRate((current) => ({ ...current, code: value }))} required />
          <Field label="Name" value={rate.name} onChange={(value) => setRate((current) => ({ ...current, name: value }))} required />
          <Field label="Rate %" type="number" value={rate.rate} onChange={(value) => setRate((current) => ({ ...current, rate: value }))} required />
          <SelectField label="Category" value={rate.tax_category_id} onChange={(value) => setRate((current) => ({ ...current, tax_category_id: value }))} options={[["", "No category"], ...((categories.data?.items ?? []) as Row[]).map((row) => [row.id, row.name] as [string, string])]} />
          <Field label="Jurisdiction" value={rate.jurisdiction} onChange={(value) => setRate((current) => ({ ...current, jurisdiction: value }))} />
          <label className="flex items-end gap-2 pb-2 text-xs"><input type="checkbox" checked={rate.is_inclusive_default} onChange={(event) => setRate((current) => ({ ...current, is_inclusive_default: event.target.checked }))} />Inclusive by default</label>
          <div className="sm:col-span-2"><Button disabled={!canManage || createRate.isPending}><Plus className="mr-2 size-4" />Add tax rate</Button></div>
        </form>
        <TableShell headers={["Code", "Name", "Rate", "Jurisdiction", "Inclusive", "Status"]} empty="No tax rates configured.">
          {((rates.data?.items ?? []) as Row[]).map((row) => <tr key={row.id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3">{Number(row.rate).toFixed(2)}%</td><td className="px-4 py-3">{row.jurisdiction ?? "—"}</td><td className="px-4 py-3">{row.is_inclusive_default ? "Yes" : "No"}</td><td className="px-4 py-3">{row.is_active ? "Active" : "Inactive"}</td></tr>)}
        </TableShell>
      </Panel>
    </div>
  </>;
}

export function PeriodsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [message, setMessage] = useState("");
  const [year, setYear] = useState({ name: "", start_date: `${new Date().getFullYear()}-01-01`, end_date: `${new Date().getFullYear()}-12-31` });
  const [period, setPeriod] = useState({ financial_year_id: "", name: "", start_date: monthStart(), end_date: today() });
  const canManage = Boolean(organizationId && hasPermission("accounting.periods.manage", organizationId));
  const canReopen = Boolean(organizationId && hasPermission("accounting.periods.reopen", organizationId));
  const years = useQuery({ queryKey: ["accounting", "financial-years", org], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/financial-years?${qs(org)}`) });
  const yearRows: Row[] = years.data?.items ?? [];
  const createYear = useMutation({
    mutationFn: () => request<Row>(`/accounting/financial-years?${qs(org)}`, { method: "POST", body: JSON.stringify(year) }),
    onSuccess: async () => { setMessage("Financial year created."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const createPeriod = useMutation({
    mutationFn: () => request<Row>(`/accounting/periods?${qs(org)}`, { method: "POST", body: JSON.stringify(period) }),
    onSuccess: async () => { setMessage("Accounting period created."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const closeYear = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/financial-years/${id}/close?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMessage("Financial year closed."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const reopenYear = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/financial-years/${id}/reopen?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMessage("Financial year reopened."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const closePeriod = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/periods/${id}/close?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMessage("Accounting period closed."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  const reopenPeriod = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/periods/${id}/reopen?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMessage("Accounting period reopened."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMessage(errorText(error)),
  });
  return <>
    <PageHeader eyebrow="Accounting" title="Financial periods" description="Fiscal years, posting periods, and controlled locking of historical records." />
    {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="Create financial year">
        <form className="grid gap-3 p-4 sm:grid-cols-3" onSubmit={(event) => { event.preventDefault(); createYear.mutate(); }}>
          <Field label="Name" value={year.name} onChange={(value) => setYear((current) => ({ ...current, name: value }))} required />
          <Field label="Start" type="date" value={year.start_date} onChange={(value) => setYear((current) => ({ ...current, start_date: value }))} required />
          <Field label="End" type="date" value={year.end_date} onChange={(value) => setYear((current) => ({ ...current, end_date: value }))} required />
          <div className="sm:col-span-3"><Button disabled={!canManage || createYear.isPending}><Plus className="mr-2 size-4" />Create year</Button></div>
        </form>
      </Panel>
      <Panel title="Create accounting period">
        <form className="grid gap-3 p-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); createPeriod.mutate(); }}>
          <SelectField label="Financial year" value={period.financial_year_id} onChange={(value) => setPeriod((current) => ({ ...current, financial_year_id: value }))} options={[["", "Select year"], ...yearRows.map((row) => [row.id, String(row.name)] as [string, string])]} />
          <Field label="Name" value={period.name} onChange={(value) => setPeriod((current) => ({ ...current, name: value }))} required />
          <Field label="Start" type="date" value={period.start_date} onChange={(value) => setPeriod((current) => ({ ...current, start_date: value }))} required />
          <Field label="End" type="date" value={period.end_date} onChange={(value) => setPeriod((current) => ({ ...current, end_date: value }))} required />
          <div className="sm:col-span-2"><Button disabled={!canManage || !period.financial_year_id || createPeriod.isPending}><Plus className="mr-2 size-4" />Create period</Button></div>
        </form>
      </Panel>
    </div>
    <div className="mt-5 space-y-4">
      {years.isLoading && <Panel className="p-8 text-sm text-muted-foreground">Loading…</Panel>}
      {!years.isLoading && yearRows.length === 0 && <Panel><EmptyState title="No fiscal years" description="Create a financial year and its accounting periods to control posting." /></Panel>}
      {yearRows.map((row) => <Panel key={row.id} className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b p-4">
          <div><p className="text-sm font-semibold">{row.name}</p><p className="text-xs text-muted-foreground">{row.start_date} to {row.end_date} · {row.status}</p></div>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => closeYear.mutate(row.id)} disabled={!canManage || row.status !== "open"}>Close year</Button>
            <Button size="sm" variant="outline" onClick={() => reopenYear.mutate(row.id)} disabled={!canReopen || row.status === "open"}>Reopen year</Button>
          </div>
        </div>
        <TableShell headers={["Period", "Start", "End", "Status", "Actions"]} empty="No periods in this year.">
          {(row.periods ?? []).map((item: Row) => <tr key={item.id}>
            <td className="px-4 py-3">{item.name}</td><td className="px-4 py-3">{item.start_date}</td><td className="px-4 py-3">{item.end_date}</td>
            <td className="px-4 py-3"><span className="capitalize">{item.status}</span></td>
            <td className="px-4 py-3"><div className="flex gap-2"><Button size="sm" variant="outline" onClick={() => closePeriod.mutate(item.id)} disabled={!canManage || item.status !== "open"}>Close</Button><Button size="sm" variant="outline" onClick={() => reopenPeriod.mutate(item.id)} disabled={!canReopen || item.status === "open"}>Reopen</Button></div></td>
          </tr>)}
        </TableShell>
      </Panel>)}
    </div>
  </>;
}

export function CashBankPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [message, setMessage] = useState("");
  const [bank, setBank] = useState({ name: "", account_id: "", bank_name: "", account_number: "", opening_balance: "0", currency: "" });
  const [transfer, setTransfer] = useState({ from_bank_account_id: "", to_bank_account_id: "", amount: "", transfer_date: today(), reference: "", description: "" });
  const [cash, setCash] = useState({ account_id: "", counter_account_id: "", amount: "", transaction_date: today(), reference: "", description: "" });
  const canManage = Boolean(organizationId && hasPermission("accounting.bank.manage", organizationId));
  const accounts = useQuery({ queryKey: ["accounting", "accounts", org, "bank"], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/accounts?${qs(org, { limit: "500" })}`) });
  const banks = useQuery({ queryKey: ["accounting", "bank-accounts", org, branchId], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/bank-accounts?${qs(org, { branch_id: branchId })}`) });
  const summary = useQuery({ queryKey: ["accounting", "cash-bank", org, branchId], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/reports/cash-bank?${qs(org, { branch_id: branchId })}`) });
  const refresh = async (text: string) => { setMessage(text); await qc.invalidateQueries({ queryKey: ["accounting"] }); };
  const createBank = useMutation({
    mutationFn: () => request<Row>(`/accounting/bank-accounts?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...bank, branch_id: branchId || null, opening_balance: Number(bank.opening_balance || 0), currency: bank.currency || null }) }),
    onSuccess: async () => { setBank({ name: "", account_id: "", bank_name: "", account_number: "", opening_balance: "0", currency: "" }); await refresh("Bank account created."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const createTransfer = useMutation({
    mutationFn: () => request<Row>(`/accounting/bank-transfers?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...transfer, amount: Number(transfer.amount), idempotency_key: `ui-transfer-${transfer.from_bank_account_id}-${transfer.to_bank_account_id}-${transfer.amount}-${transfer.transfer_date}` }) }),
    onSuccess: async () => { setTransfer((current) => ({ ...current, amount: "", reference: "", description: "" })); await refresh("Bank transfer posted."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const cashAction = useMutation({
    mutationFn: (kind: "receipts" | "payments") => request<Row>(`/accounting/cash/${kind}?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...cash, amount: Number(cash.amount), idempotency_key: `ui-cash-${kind}-${cash.account_id}-${cash.counter_account_id}-${cash.amount}-${cash.transaction_date}` }) }),
    onSuccess: async () => { setCash((current) => ({ ...current, amount: "", reference: "", description: "" })); await refresh("Cash transaction posted."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const accountOptions = ((accounts.data?.items ?? []) as Row[]).filter((row) => row.allow_posting).map((row) => [row.id, `${row.code} · ${row.name}`] as [string, string]);
  const bankOptions = ((banks.data?.items ?? []) as Row[]).filter((row) => row.is_active).map((row) => [row.id, String(row.name)] as [string, string]);
  return <>
    <PageHeader eyebrow="Accounting" title="Cash & bank" description="Bank accounts, cash receipts and payments, transfers, balances, and reconciliation." actions={<Link className="inline-flex h-10 items-center rounded-md border px-4 text-sm" to="/app/accounting/reconciliation">Reconcile</Link>} />
    {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
    <div className="mb-4 grid gap-3 sm:grid-cols-3"><Metric label="Bank GL balance" value={money(summary.data?.total_gl_balance)} /><Metric label="Unreconciled statement" value={money(summary.data?.total_unreconciled)} /><Metric label="Bank accounts" value={String((banks.data?.items ?? []).length)} /></div>
    <Panel title="Bank accounts" className="overflow-hidden">
      <TableShell headers={["Name", "Bank", "GL account", "Currency", "GL balance", "Unreconciled", "Status"]} empty="No bank accounts configured.">
        {((banks.data?.items ?? []) as Row[]).map((row) => <tr key={row.id}><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3">{row.bank_name ?? "—"}</td><td className="px-4 py-3 font-mono">{row.account_code}</td><td className="px-4 py-3">{row.currency}</td><td className="px-4 py-3">{money(row.gl_balance, row.currency)}</td><td className="px-4 py-3">{row.unreconciled_count} · {money(row.unreconciled_amount, row.currency)}</td><td className="px-4 py-3">{row.is_active ? "Active" : "Inactive"}</td></tr>)}
      </TableShell>
    </Panel>
    <div className="mt-5 grid gap-5 xl:grid-cols-2">
      <Panel title="Add bank account"><form className="grid gap-3 p-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); createBank.mutate(); }}>
        <Field label="Name" value={bank.name} onChange={(value) => setBank((current) => ({ ...current, name: value }))} required />
        <SelectField label="GL account" value={bank.account_id} onChange={(value) => setBank((current) => ({ ...current, account_id: value }))} options={[["", "Select account"], ...accountOptions]} />
        <Field label="Bank name" value={bank.bank_name} onChange={(value) => setBank((current) => ({ ...current, bank_name: value }))} />
        <Field label="Account number" value={bank.account_number} onChange={(value) => setBank((current) => ({ ...current, account_number: value }))} />
        <Field label="Opening balance" type="number" value={bank.opening_balance} onChange={(value) => setBank((current) => ({ ...current, opening_balance: value }))} />
        <div className="flex items-end"><Button className="w-full" disabled={!canManage || !bank.account_id || createBank.isPending}><Plus className="mr-2 size-4" />Add account</Button></div>
      </form></Panel>
      <Panel title="Bank transfer"><form className="grid gap-3 p-4 sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); createTransfer.mutate(); }}>
        <SelectField label="From" value={transfer.from_bank_account_id} onChange={(value) => setTransfer((current) => ({ ...current, from_bank_account_id: value }))} options={[["", "Select source"], ...bankOptions]} />
        <SelectField label="To" value={transfer.to_bank_account_id} onChange={(value) => setTransfer((current) => ({ ...current, to_bank_account_id: value }))} options={[["", "Select destination"], ...bankOptions]} />
        <Field label="Amount" type="number" value={transfer.amount} onChange={(value) => setTransfer((current) => ({ ...current, amount: value }))} required />
        <Field label="Date" type="date" value={transfer.transfer_date} onChange={(value) => setTransfer((current) => ({ ...current, transfer_date: value }))} />
        <Field label="Reference" value={transfer.reference} onChange={(value) => setTransfer((current) => ({ ...current, reference: value }))} />
        <div className="flex items-end"><Button className="w-full" disabled={!canManage || !transfer.from_bank_account_id || !transfer.to_bank_account_id || createTransfer.isPending}><ArrowLeftRight className="mr-2 size-4" />Transfer</Button></div>
      </form></Panel>
      <Panel title="Cash receipt or payment" className="xl:col-span-2"><form className="grid gap-3 p-4 sm:grid-cols-3" onSubmit={(event) => event.preventDefault()}>
        <SelectField label="Cash/bank account" value={cash.account_id} onChange={(value) => setCash((current) => ({ ...current, account_id: value }))} options={[["", "Select account"], ...accountOptions]} />
        <SelectField label="Counter account" value={cash.counter_account_id} onChange={(value) => setCash((current) => ({ ...current, counter_account_id: value }))} options={[["", "Select account"], ...accountOptions]} />
        <Field label="Amount" type="number" value={cash.amount} onChange={(value) => setCash((current) => ({ ...current, amount: value }))} required />
        <Field label="Date" type="date" value={cash.transaction_date} onChange={(value) => setCash((current) => ({ ...current, transaction_date: value }))} />
        <Field label="Reference" value={cash.reference} onChange={(value) => setCash((current) => ({ ...current, reference: value }))} />
        <Field label="Description" value={cash.description} onChange={(value) => setCash((current) => ({ ...current, description: value }))} />
        <div className="flex gap-2 sm:col-span-3"><Button variant="outline" onClick={() => cashAction.mutate("receipts")} disabled={!canManage || !cash.account_id || !cash.counter_account_id || cashAction.isPending}>Record receipt</Button><Button variant="outline" onClick={() => cashAction.mutate("payments")} disabled={!canManage || !cash.account_id || !cash.counter_account_id || cashAction.isPending}>Record payment</Button></div>
      </form></Panel>
    </div>
  </>;
}

export function BankReconciliationPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [bankAccountId, setBankAccountId] = useState("");
  const [message, setMessage] = useState("");
  const [line, setLine] = useState({ statement_date: today(), description: "", amount: "", reference: "", external_id: "" });
  const [candidateFor, setCandidateFor] = useState("");
  const canManage = Boolean(organizationId && hasPermission("accounting.bank.manage", organizationId));
  const canReconcile = Boolean(organizationId && hasPermission("accounting.bank.reconcile", organizationId));
  const banks = useQuery({ queryKey: ["accounting", "bank-accounts", org, branchId], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/bank-accounts?${qs(org, { branch_id: branchId })}`) });
  const lines = useQuery({ queryKey: ["accounting", "statement-lines", org, bankAccountId], enabled: Boolean(org && bankAccountId), queryFn: () => request<Row>(`/accounting/bank-statement-lines?${qs(org, { bank_account_id: bankAccountId, limit: "200" })}`) });
  const candidates = useQuery({ queryKey: ["accounting", "candidates", org, candidateFor], enabled: Boolean(org && candidateFor), queryFn: () => request<Row>(`/accounting/bank-statement-lines/${candidateFor}/candidates?${qs(org)}`) });
  const refresh = async (text: string) => { setMessage(text); await qc.invalidateQueries({ queryKey: ["accounting"] }); };
  const createLine = useMutation({
    mutationFn: () => request<Row>(`/accounting/bank-statement-lines?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...line, bank_account_id: bankAccountId, amount: Number(line.amount), external_id: line.external_id || null, reference: line.reference || null }) }),
    onSuccess: async () => { setLine({ statement_date: today(), description: "", amount: "", reference: "", external_id: "" }); await refresh("Statement line added."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const match = useMutation({
    mutationFn: (payload: { statement_line_id: string; journal_entry_id: string }) => request<Row>(`/accounting/bank-reconciliation/match?${qs(org)}`, { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: async () => { setCandidateFor(""); await refresh("Statement line reconciled."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const unmatch = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/bank-reconciliation/unmatch/${id}?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { await refresh("Statement line unreconciled."); },
    onError: (error) => setMessage(errorText(error)),
  });
  const bankOptions = ((banks.data?.items ?? []) as Row[]).filter((row) => row.is_active).map((row) => [row.id, String(row.name)] as [string, string]);
  return <>
    <PageHeader eyebrow="Accounting" title="Bank reconciliation" description="Match statement lines to posted journal entries with amount and date controls." />
    {message && <p role="status" className="mb-3 text-sm text-muted-foreground">{message}</p>}
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><SelectField label="Bank account" value={bankAccountId} onChange={(value) => { setBankAccountId(value); setCandidateFor(""); }} options={[["", "Select bank account"], ...bankOptions]} /><Button variant="outline" onClick={() => void qc.invalidateQueries({ queryKey: ["accounting"] })}><RefreshCw className="mr-2 size-4" />Refresh</Button></div></Panel>
    {!bankAccountId ? <Panel><EmptyState title="Select a bank account" description="Choose an account to view statement lines and reconciliation candidates." /></Panel> : <>
      <Panel title="Add statement line" className="mb-4"><form className="grid gap-3 p-4 sm:grid-cols-3" onSubmit={(event) => { event.preventDefault(); createLine.mutate(); }}>
        <Field label="Date" type="date" value={line.statement_date} onChange={(value) => setLine((current) => ({ ...current, statement_date: value }))} required />
        <Field label="Description" value={line.description} onChange={(value) => setLine((current) => ({ ...current, description: value }))} required />
        <Field label="Amount" type="number" value={line.amount} onChange={(value) => setLine((current) => ({ ...current, amount: value }))} required />
        <Field label="Reference" value={line.reference} onChange={(value) => setLine((current) => ({ ...current, reference: value }))} />
        <Field label="External ID" value={line.external_id} onChange={(value) => setLine((current) => ({ ...current, external_id: value }))} />
        <div className="flex items-end"><Button className="w-full" disabled={!canManage || createLine.isPending}>Add line</Button></div>
      </form></Panel>
      <Panel className="overflow-hidden">{lines.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <TableShell headers={["Date", "Description", "Reference", "Amount", "Status", "Matched entry", "Action"]} empty="No statement lines for this account.">
        {((lines.data?.items ?? []) as Row[]).map((row) => <tr key={row.id}>
          <td className="px-4 py-3">{row.statement_date}</td><td className="px-4 py-3">{row.description}</td><td className="px-4 py-3">{row.reference ?? "—"}</td>
          <td className="px-4 py-3">{money(row.amount)}</td><td className="px-4 py-3 capitalize">{row.status}</td><td className="px-4 py-3 font-mono text-[11px]">{row.matched_journal_entry_id ?? "—"}</td>
          <td className="px-4 py-3"><div className="flex gap-2">{row.status === "reconciled" ? <Button size="sm" variant="outline" onClick={() => unmatch.mutate(row.id)} disabled={!canReconcile || unmatch.isPending}>Unmatch</Button> : <Button size="sm" variant="outline" onClick={() => setCandidateFor(candidateFor === row.id ? "" : row.id)} disabled={!canReconcile}>Candidates</Button>}</div></td>
        </tr>)}
      </TableShell>}</Panel>
      {candidateFor && <Panel title="Matching journal entries" className="mt-4 overflow-hidden">
        {candidates.isLoading ? <div className="p-6 text-sm text-muted-foreground">Loading candidates…</div> : <TableShell headers={["Journal", "Date", "Type", "Description", "Amount", "Action"]} empty="No posted journal entry matches this statement amount within 14 days.">
          {((candidates.data?.items ?? []) as Row[]).map((row) => <tr key={row.entry_id}><td className="px-4 py-3 font-mono">{row.number}</td><td className="px-4 py-3">{row.entry_date}</td><td className="px-4 py-3">{row.journal_type}</td><td className="px-4 py-3">{row.description ?? "—"}</td><td className="px-4 py-3">{money(row.amount)}</td><td className="px-4 py-3"><Button size="sm" onClick={() => match.mutate({ statement_line_id: candidateFor, journal_entry_id: row.entry_id })} disabled={!canReconcile || match.isPending}>Match</Button></td></tr>)}
        </TableShell>}
      </Panel>}
    </>}
  </>;
}

export function CashFlowPage() {
  const { request, download } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const report = useQuery({ queryKey: ["accounting", "cash-flow", org, branchId, range], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/reports/cash-flow?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null })}`) });
  const sections: Row[] = report.data?.sections ?? [];
  return <>
    <PageHeader eyebrow="Reports" title="Cash flow" description="Cash and bank movements derived from posted entries, grouped as operating, investing, and financing."
      actions={<Button variant="outline" onClick={() => void download(`/accounting/reports/cash-flow?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null, format: "csv" })}`, "cash-flow.csv")}><Download className="mr-2 size-4" />CSV</Button>} />
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="From" type="date" value={range.from} onChange={(value) => setRange((current) => ({ ...current, from: value }))} /><Field label="To" type="date" value={range.to} onChange={(value) => setRange((current) => ({ ...current, to: value }))} /></div></Panel>
    <div className="mb-4 grid gap-3 sm:grid-cols-3"><Metric label="Opening cash" value={money(report.data?.opening_cash)} /><Metric label="Net change" value={money(report.data?.net_change)} /><Metric label="Closing cash" value={money(report.data?.closing_cash)} /></div>
    {report.isLoading ? <Panel className="p-8 text-sm text-muted-foreground">Loading…</Panel> : sections.length === 0 ? <Panel><EmptyState title="No cash movements" description="Post journal entries touching cash or bank accounts to populate this report." /></Panel> : <div className="grid gap-4 lg:grid-cols-3">{sections.map((section) => <Panel key={section.category} title={String(section.category)} className="overflow-hidden"><TableShell headers={["Code", "Account", "Amount"]} empty="No movements.">{(section.items ?? []).map((row: Row) => <tr key={`${row.code}-${row.name}`}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3">{money(row.amount)}</td></tr>)}</TableShell><div className="flex justify-between border-t px-4 py-3 text-sm font-semibold"><span>Total</span><span>{money(section.total)}</span></div></Panel>)}</div>}
  </>;
}

export function JournalReportPage() {
  const { request, download } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [filters, setFilters] = useState({ status: "", journal_type: "", from: monthStart(), to: today() });
  const [page, setPage] = useState(0);
  const limit = 25;
  const report = useQuery({ queryKey: ["accounting", "journal-report", org, branchId, filters, page], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/reports/journal?${qs(org, { branch_id: branchId, status: filters.status || null, journal_type: filters.journal_type || null, date_from: filters.from || null, date_to: filters.to || null, offset: String(page * limit), limit: String(limit) })}`) });
  const rows: Row[] = report.data?.items ?? [];
  const total = Number(report.data?.total ?? 0);
  const pages = Math.max(1, Math.ceil(total / limit));
  return <>
    <PageHeader eyebrow="Reports" title="Journal report" description="Posted and drafted journal headers with totals, filters, and CSV export."
      actions={<Button variant="outline" onClick={() => void download(`/accounting/reports/journal?${qs(org, { branch_id: branchId, status: filters.status || null, journal_type: filters.journal_type || null, date_from: filters.from || null, date_to: filters.to || null, format: "csv" })}`, "journal-report.csv")}><Download className="mr-2 size-4" />CSV</Button>} />
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="From" type="date" value={filters.from} onChange={(value) => { setPage(0); setFilters((current) => ({ ...current, from: value })); }} /><Field label="To" type="date" value={filters.to} onChange={(value) => { setPage(0); setFilters((current) => ({ ...current, to: value })); }} /><SelectField label="Status" value={filters.status} onChange={(value) => { setPage(0); setFilters((current) => ({ ...current, status: value })); }} options={[["", "All"], ["draft", "Draft"], ["posted", "Posted"], ["reversed", "Reversed"]]} /><Field label="Type" value={filters.journal_type} onChange={(value) => { setPage(0); setFilters((current) => ({ ...current, journal_type: value })); }} /></div></Panel>
    <Panel className="overflow-hidden">{report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <><TableShell headers={["Journal", "Date", "Type", "Status", "Reference", "Description", "Debit", "Credit"]} empty="No journal entries match these filters.">
      {rows.map((row) => <tr key={row.id}><td className="px-4 py-3 font-mono">{row.number}</td><td className="px-4 py-3">{row.entry_date}</td><td className="px-4 py-3">{row.journal_type}</td><td className="px-4 py-3 capitalize">{row.status}</td><td className="px-4 py-3">{row.reference ?? "—"}</td><td className="px-4 py-3">{row.description ?? "—"}</td><td className="px-4 py-3">{money(row.total_debit, row.currency)}</td><td className="px-4 py-3">{money(row.total_credit, row.currency)}</td></tr>)}
    </TableShell><div className="flex items-center justify-between border-t px-4 py-3 text-xs text-muted-foreground"><span>{total} entries</span><div className="flex items-center gap-2"><Button size="sm" variant="outline" onClick={() => setPage((current) => Math.max(0, current - 1))} disabled={page === 0}>Previous</Button><span>Page {page + 1} of {pages}</span><Button size="sm" variant="outline" onClick={() => setPage((current) => Math.min(pages - 1, current + 1))} disabled={page >= pages - 1}>Next</Button></div></div></>}</Panel>
  </>;
}

export function TaxSummaryPage() {
  const { request, download } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [range, setRange] = useState({ from: `${new Date().getFullYear()}-01-01`, to: today() });
  const report = useQuery({ queryKey: ["accounting", "tax-summary", org, branchId, range], enabled: Boolean(org), queryFn: () => request<Row>(`/accounting/reports/tax-summary?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null })}`) });
  return <>
    <PageHeader eyebrow="Reports" title="Tax summary" description="Tax collected, tax paid, net position, and actual rate-level sales and purchase tax."
      actions={<Button variant="outline" onClick={() => void download(`/accounting/reports/tax-summary?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null, format: "csv" })}`, "tax-summary.csv")}><Download className="mr-2 size-4" />CSV</Button>} />
    <Panel className="mb-4 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="From" type="date" value={range.from} onChange={(value) => setRange((current) => ({ ...current, from: value }))} /><Field label="To" type="date" value={range.to} onChange={(value) => setRange((current) => ({ ...current, to: value }))} /></div></Panel>
    <div className="mb-4 grid gap-3 sm:grid-cols-3"><Metric label="Tax collected" value={money(report.data?.tax_collected)} /><Metric label="Tax paid" value={money(report.data?.tax_paid)} /><Metric label="Net tax" value={money(report.data?.net_tax)} /></div>
    <div className="grid gap-4 xl:grid-cols-2">
      <Panel title="Tax ledger accounts" className="overflow-hidden"><TableShell headers={["Code", "Account", "Role", "Debit", "Credit", "Collected", "Paid"]} empty="Install the default chart to map tax accounts.">
        {((report.data?.rows ?? []) as Row[]).map((row) => <tr key={row.account_id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3">{row.role}</td><td className="px-4 py-3">{money(row.debit)}</td><td className="px-4 py-3">{money(row.credit)}</td><td className="px-4 py-3">{money(row.tax_collected)}</td><td className="px-4 py-3">{money(row.tax_paid)}</td></tr>)}
      </TableShell></Panel>
      <Panel title="Sales tax by rate" className="overflow-hidden"><TableShell headers={["Rate", "Taxable", "Tax"]} empty="No posted sales tax in this period.">
        {((report.data?.sales_by_rate ?? []) as Row[]).map((row) => <tr key={String(row.rate)}><td className="px-4 py-3">{Number(row.rate).toFixed(2)}%</td><td className="px-4 py-3">{money(row.taxable)}</td><td className="px-4 py-3">{money(row.tax)}</td></tr>)}
      </TableShell></Panel>
      <Panel title="Purchase tax by rate" className="overflow-hidden xl:col-span-2"><TableShell headers={["Rate", "Taxable", "Tax"]} empty="No posted purchase tax in this period.">
        {((report.data?.purchase_by_rate ?? []) as Row[]).map((row) => <tr key={String(row.rate)}><td className="px-4 py-3">{Number(row.rate).toFixed(2)}%</td><td className="px-4 py-3">{money(row.taxable)}</td><td className="px-4 py-3">{money(row.tax)}</td></tr>)}
      </TableShell></Panel>
    </div>
  </>;
}
