import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeftRight, BookOpen, ChartPie, FileBarChart, Landmark, Plus, RefreshCw,
  Search, Settings2, Trash2, Wallet,
} from "lucide-react";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";
import {
  BankReconciliationPage, CashBankPage, CashFlowPage, JournalReportPage, PayablesPage,
  PeriodsPage, ReceivablesPage, TaxPage, TaxSummaryPage,
} from "@/accounting/AccountingControlsPages";

type Row = Record<string, any>;

export type AccountingPageKind =
  | "dashboard" | "accounts" | "account-new" | "account-edit" | "categories"
  | "journals" | "journal-new" | "journal-detail" | "reports"
  | "trial-balance" | "ledger" | "profit-loss" | "balance-sheet"
  | "receivables" | "payables" | "cash-bank" | "reconciliation" | "tax" | "periods"
  | "cash-flow" | "journal-report" | "tax-summary";

const ACCOUNT_TYPES = ["asset", "liability", "equity", "revenue", "expense"];
const SYSTEM_ROLES = [
  "accounts_receivable", "accounts_payable", "cash", "bank", "sales_revenue",
  "tax_payable", "tax_receivable", "inventory", "cost_of_goods_sold", "purchases",
  "general_expense", "retained_earnings", "opening_balance_equity",
];
const today = () => new Date().toISOString().slice(0, 10);
const monthStart = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0, 10); };
const money = (value: unknown, currency = "USD") =>
  `${currency} ${Number(value ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const qs = (org: string, extra?: Record<string, string | null | undefined>) => {
  const params = new URLSearchParams({ organization_id: org });
  Object.entries(extra ?? {}).forEach(([key, value]) => { if (value) params.set(key, value); });
  return params.toString();
};

export function AccountingPage({ page }: { page: AccountingPageKind }) {
  if (page === "dashboard") return <AccountingDashboard />;
  if (page === "accounts") return <AccountsPage />;
  if (page === "account-new" || page === "account-edit") return <AccountFormPage mode={page === "account-edit" ? "edit" : "create"} />;
  if (page === "categories") return <CategoriesPage />;
  if (page === "journals") return <JournalsPage />;
  if (page === "journal-new") return <JournalFormPage />;
  if (page === "journal-detail") return <JournalDetailPage />;
  if (page === "reports") return <ReportsOverview />;
  if (page === "trial-balance") return <TrialBalancePage />;
  if (page === "ledger") return <LedgerPage />;
  if (page === "profit-loss") return <ProfitLossPage />;
  if (page === "balance-sheet") return <BalanceSheetPage />;
  if (page === "receivables") return <ReceivablesPage />;
  if (page === "payables") return <PayablesPage />;
  if (page === "cash-bank") return <CashBankPage />;
  if (page === "reconciliation") return <BankReconciliationPage />;
  if (page === "tax") return <TaxPage />;
  if (page === "periods") return <PeriodsPage />;
  if (page === "cash-flow") return <CashFlowPage />;
  if (page === "journal-report") return <JournalReportPage />;
  return <TaxSummaryPage />;
}

function AccountingDashboard() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const canManage = Boolean(organizationId && hasPermission("accounting.manage", organizationId));
  const summary = useQuery({
    queryKey: ["accounting", "summary", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/summary?${qs(org)}`),
  });
  const setup = useMutation({
    mutationFn: () => request<Row>(`/accounting/setup/defaults?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["accounting"] }); },
  });
  const cards: Array<[string, string, unknown]> = [
    ["Accounts", "Chart of accounts", summary.data?.accounts],
    ["Journal entries", `${summary.data?.draft_entries ?? 0} drafts`, summary.data?.journal_entries],
    ["Total assets", "Balance sheet", money(summary.data?.total_assets, summary.data?.currency)],
    ["Net profit (month)", "Revenue less expenses", money(summary.data?.month_net_profit, summary.data?.currency)],
  ];
  return <>
    <PageHeader eyebrow="Accounting" title="Finance overview" description="Chart of accounts, journals and financial statements for the selected workspace."
      actions={canManage ? <Button onClick={() => setup.mutate()} disabled={setup.isPending}>{setup.isPending ? "Installing…" : <><Settings2 className="mr-2 size-4" />Install default chart</>}</Button> : undefined} />
    {setup.isSuccess && <p role="status" className="mb-3 text-sm text-muted-foreground">Default chart checked: {setup.data?.accounts_created ?? 0} new accounts.</p>}
    {summary.isError && <p role="alert" className="mb-3 text-sm text-destructive">Could not load accounting summary.</p>}
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {cards.map(([label, hint, value]) => <Panel key={label} className="p-5"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-2 text-xl font-semibold">{value === undefined || value === null ? "—" : String(value)}</p><p className="mt-1 text-[11px] text-muted-foreground">{hint}</p></Panel>)}
    </div>
    <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <QuickLink to="/app/accounting/accounts" icon={Wallet} title="Chart of accounts" description="Browse and maintain ledger accounts." />
      <QuickLink to="/app/accounting/journals" icon={BookOpen} title="Journal entries" description="Review, post and reverse double-entry journals." />
      <QuickLink to="/app/accounting/trial-balance" icon={FileBarChart} title="Trial balance" description="Verify debits equal credits." />
      <QuickLink to="/app/accounting/ledger" icon={Landmark} title="General ledger" description="Account movement with running balance." />
      <QuickLink to="/app/accounting/profit-loss" icon={ChartPie} title="Profit & loss" description="Revenue and expense performance." />
      <QuickLink to="/app/accounting/balance-sheet" icon={ArrowLeftRight} title="Balance sheet" description="Assets, liabilities and equity." />
      <QuickLink to="/app/accounting/receivables" icon={FileBarChart} title="Receivables" description="Customer ageing, balances and statements." />
      <QuickLink to="/app/accounting/payables" icon={FileBarChart} title="Payables" description="Supplier ageing, balances and statements." />
      <QuickLink to="/app/accounting/cash-bank" icon={Landmark} title="Cash & bank" description="Bank accounts, transfers and cash transactions." />
      <QuickLink to="/app/accounting/reconciliation" icon={RefreshCw} title="Bank reconciliation" description="Match statement lines to journals." />
      <QuickLink to="/app/accounting/tax" icon={Settings2} title="Tax management" description="Tax categories, rates and summaries." />
      <QuickLink to="/app/accounting/periods" icon={BookOpen} title="Financial periods" description="Close and lock historical posting periods." />
    </div>
  </>;
}

function QuickLink({ to, icon: Icon, title, description }: { to: string; icon: typeof Wallet; title: string; description: string }) {
  return <Link to={to} className="flex items-start gap-3 rounded-xl border bg-card p-4 transition hover:bg-muted/30">
    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span>
    <span><span className="block text-sm font-medium">{title}</span><span className="mt-0.5 block text-xs text-muted-foreground">{description}</span></span>
  </Link>;
}

function AccountsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [msg, setMsg] = useState("");
  const canManage = Boolean(organizationId && hasPermission("accounting.manage", organizationId));
  const accounts = useQuery({
    queryKey: ["accounting", "accounts", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/accounts?${qs(org, { limit: "500" })}`),
  });
  const setup = useMutation({
    mutationFn: () => request<Row>(`/accounting/setup/defaults?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMsg("Default chart installed."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  const remove = useMutation({
    mutationFn: (id: string) => request<Row>(`/accounting/accounts/${id}?${qs(org)}`, { method: "DELETE" }),
    onSuccess: async () => { setMsg("Account deleted."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  const rows: Row[] = useMemo(() => (accounts.data?.items ?? []).filter((row: Row) =>
    `${row.code} ${row.name} ${row.account_type}`.toLowerCase().includes(search.toLowerCase())), [accounts.data, search]);
  return <>
    <PageHeader eyebrow="Accounting" title="Chart of accounts" description="Ledger accounts used by journals, sales and purchasing postings."
      actions={canManage ? <div className="flex gap-2"><Button variant="outline" onClick={() => setup.mutate()} disabled={setup.isPending}><Settings2 className="mr-2 size-4" />Defaults</Button><Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to="/app/accounting/accounts/new"><Plus className="mr-2 size-4" />New account</Link></div> : undefined} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <Panel className="overflow-hidden">
      <div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search accounts" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by code, name or type…" /></div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground"><Link className="text-primary hover:underline" to="/app/accounting/categories">Categories</Link><span>{accounts.data?.total ?? rows.length} accounts</span></div>
      </div>
      {accounts.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : accounts.isError ? <div role="alert" className="p-8 text-sm text-destructive">Could not load accounts.</div> : rows.length === 0 ? <EmptyState title="No accounts yet" description="Install the default chart or create your first ledger account." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Code", "Name", "Type", "Normal", "Posting", "System", ""].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 font-mono font-medium">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3 capitalize">{row.account_type}</td><td className="px-4 py-3 capitalize">{row.normal_balance}</td><td className="px-4 py-3">{row.allow_posting ? "Yes" : "Header"}</td><td className="px-4 py-3">{row.system_role ? <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10px] text-primary">{row.system_role}</span> : "—"}</td><td className="px-4 py-3 text-right">{canManage && <span className="inline-flex gap-3"><Link className="text-primary hover:underline" to={`/app/accounting/accounts/${row.id}/edit`}>Edit</Link>{!row.is_system && <button className="text-destructive hover:underline" onClick={() => remove.mutate(row.id)} disabled={remove.isPending}>Delete</button>}</span>}</td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function CategoriesPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const canManage = Boolean(organizationId && hasPermission("accounting.manage", organizationId));
  const [form, setForm] = useState({ code: "", name: "", description: "" });
  const [msg, setMsg] = useState("");
  const categories = useQuery({
    queryKey: ["accounting", "categories", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/account-categories?${qs(org, { include_inactive: "true" })}`),
  });
  const create = useMutation({
    mutationFn: () => request<Row>(`/accounting/account-categories?${qs(org)}`, { method: "POST", body: JSON.stringify({ ...form, description: form.description || null }) }),
    onSuccess: async () => { setForm({ code: "", name: "", description: "" }); setMsg("Category created."); await qc.invalidateQueries({ queryKey: ["accounting"] }); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  const rows: Row[] = categories.data?.items ?? [];
  return <>
    <PageHeader eyebrow="Accounting" title="Account categories" description="Group ledger accounts into standard financial statement sections." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/accounts">Back to accounts</Link>} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
      <Panel className="overflow-hidden" title="Categories" description="Categories are scoped to this organization.">
        {categories.isLoading ? <div className="p-6 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No categories" description="Install the default chart or create a category." /> : <table className="w-full text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Code", "Name", "Status"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3"><StatusBadge value={row.is_active ? "active" : "inactive"} /></td></tr>)}</tbody></table>}
      </Panel>
      {canManage && <Panel title="New category" description="Provide a unique code and display name." className="p-5">
        <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); setMsg(""); create.mutate(); }}>
          <Field label="Code" value={form.code} onChange={(value) => setForm((current) => ({ ...current, code: value }))} required />
          <Field label="Name" value={form.name} onChange={(value) => setForm((current) => ({ ...current, name: value }))} required />
          <Field label="Description" value={form.description} onChange={(value) => setForm((current) => ({ ...current, description: value }))} />
          <Button disabled={create.isPending}>{create.isPending ? "Saving…" : "Create category"}</Button>
        </form>
      </Panel>}
    </div>
  </>;
}

function AccountFormPage({ mode }: { mode: "create" | "edit" }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const params = useParams();
  const navigate = useNavigate();
  const id = params.id;
  const detail = useQuery({
    queryKey: ["accounting", "account", org, id],
    enabled: mode === "edit" && Boolean(org) && Boolean(id),
    queryFn: () => request<Row>(`/accounting/accounts/${id}?${qs(org)}`),
  });
  const accounts = useQuery({
    queryKey: ["accounting", "accounts", org, "form"],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/accounts?${qs(org, { limit: "500" })}`),
  });
  const categories = useQuery({
    queryKey: ["accounting", "categories", org, "form"],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/account-categories?${qs(org)}`),
  });
  const [msg, setMsg] = useState("");
  const save = useMutation({
    mutationFn: (payload: Row) => request<Row>(`/accounting/accounts${mode === "edit" ? `/${id}` : ""}?${qs(org)}`, { method: mode === "edit" ? "PUT" : "POST", body: JSON.stringify(payload) }),
    onSuccess: async (row) => { await qc.invalidateQueries({ queryKey: ["accounting"] }); navigate(`/app/accounting/accounts/${row.id}/edit`); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  if (mode === "edit" && detail.isLoading) return <div className="p-8 text-sm text-muted-foreground">Loading account…</div>;
  if (mode === "edit" && detail.isError) return <div role="alert" className="p-8 text-sm text-destructive">Could not load account.</div>;
  const initial = mode === "edit" ? detail.data : undefined;
  return <>
    <PageHeader eyebrow="Accounting" title={mode === "edit" ? "Edit account" : "New account"} description="System accounts should keep their mapped role so automatic postings resolve correctly." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/accounts">Back to accounts</Link>} />
    {msg && <p role="status" className="mb-3 text-sm text-destructive">{msg}</p>}
    <AccountForm key={initial?.id ?? "new"} initial={initial} categories={categories.data?.items ?? []} accounts={accounts.data?.items ?? []} pending={save.isPending} onSubmit={(payload) => { setMsg(""); save.mutate(payload); }} />
  </>;
}

function AccountForm({ initial, categories, accounts, pending, onSubmit }: { initial?: Row; categories: Row[]; accounts: Row[]; pending: boolean; onSubmit: (payload: Row) => void }) {
  const [form, setForm] = useState({
    code: initial?.code ?? "",
    name: initial?.name ?? "",
    account_type: initial?.account_type ?? "asset",
    normal_balance: initial?.normal_balance ?? "debit",
    category_id: initial?.category_id ?? "",
    parent_id: initial?.parent_id ?? "",
    system_role: initial?.system_role ?? "",
    opening_balance: String(initial?.opening_balance ?? "0"),
    opening_balance_date: initial?.opening_balance_date ?? "",
    allow_posting: initial?.allow_posting ?? true,
    is_active: initial?.is_active ?? true,
    description: initial?.description ?? "",
  });
  const set = (key: keyof typeof form, value: string | boolean) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit({
      code: form.code,
      name: form.name,
      account_type: form.account_type,
      normal_balance: form.normal_balance,
      category_id: form.category_id || null,
      parent_id: form.parent_id || null,
      system_role: form.system_role || null,
      opening_balance: form.opening_balance || "0",
      opening_balance_date: form.opening_balance_date || null,
      allow_posting: form.allow_posting,
      is_active: form.is_active,
      description: form.description || null,
      currency: initial?.currency ?? null,
    });
  };
  return <Panel className="max-w-3xl p-5">
    <form className="grid gap-4 sm:grid-cols-2" onSubmit={submit}>
      <Field label="Code" value={form.code} onChange={(value) => set("code", value)} required />
      <Field label="Name" value={form.name} onChange={(value) => set("name", value)} required />
      <SelectField label="Account type" value={form.account_type} onChange={(value) => set("account_type", value)} options={ACCOUNT_TYPES} />
      <SelectField label="Normal balance" value={form.normal_balance} onChange={(value) => set("normal_balance", value)} options={["debit", "credit"]} />
      <SelectField label="Category" value={form.category_id} onChange={(value) => set("category_id", value)} options={[["", "No category"], ...categories.map((row) => [row.id, `${row.code} · ${row.name}`] as [string, string])]} />
      <SelectField label="Parent account" value={form.parent_id} onChange={(value) => set("parent_id", value)} options={[["", "Top level"], ...accounts.filter((row) => row.id !== initial?.id).map((row) => [row.id, `${row.code} · ${row.name}`] as [string, string])]} />
      <SelectField label="System role" value={form.system_role} onChange={(value) => set("system_role", value)} options={[["", "Not mapped"], ...SYSTEM_ROLES.map((role) => [role, role] as [string, string])]} />
      <Field label="Opening balance" type="number" value={form.opening_balance} onChange={(value) => set("opening_balance", value)} />
      <Field label="Opening balance date" type="date" value={form.opening_balance_date} onChange={(value) => set("opening_balance_date", value)} />
      <label className="flex items-center gap-2 text-xs font-medium"><input type="checkbox" checked={form.allow_posting} onChange={(event) => set("allow_posting", event.target.checked)} />Allow journal postings</label>
      <label className="flex items-center gap-2 text-xs font-medium"><input type="checkbox" checked={form.is_active} onChange={(event) => set("is_active", event.target.checked)} />Active</label>
      <div className="sm:col-span-2"><Field label="Description" value={form.description} onChange={(value) => set("description", value)} /></div>
      <div className="sm:col-span-2"><Button disabled={pending}>{pending ? "Saving…" : "Save account"}</Button></div>
    </form>
  </Panel>;
}

function JournalsPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const journals = useQuery({
    queryKey: ["accounting", "journals", org, status],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/journal-entries?${qs(org, { status: status || null, limit: "100" })}`),
  });
  const rows: Row[] = useMemo(() => (journals.data?.items ?? []).filter((row: Row) =>
    `${row.number} ${row.description ?? ""} ${row.reference ?? ""}`.toLowerCase().includes(search.toLowerCase())), [journals.data, search]);
  return <>
    <PageHeader eyebrow="Accounting" title="Journal entries" description="Double-entry journals, posted entries and reversals." actions={<Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to="/app/accounting/journals/new"><Plus className="mr-2 size-4" />New journal</Link>} />
    <Panel className="overflow-hidden">
      <div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search journals" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search number, reference or description…" /></div>
        <div className="flex items-center gap-2 text-xs"><select aria-label="Filter status" className="h-9 rounded-md border bg-background px-2" value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All statuses</option>{["draft", "posted", "reversed", "cancelled"].map((value) => <option key={value} value={value}>{value}</option>)}</select><span className="text-muted-foreground">{journals.data?.total ?? rows.length} entries</span></div>
      </div>
      {journals.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : journals.isError ? <div role="alert" className="p-8 text-sm text-destructive">Could not load journal entries.</div> : rows.length === 0 ? <EmptyState title="No journal entries" description="Post a journal to begin building the ledger." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Number", "Date", "Type", "Description", "Debit", "Credit", "Status", ""].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 font-medium">{row.number}</td><td className="px-4 py-3">{row.entry_date}</td><td className="px-4 py-3 capitalize">{String(row.journal_type).replaceAll("_", " ")}</td><td className="max-w-[240px] truncate px-4 py-3">{row.description ?? row.reference ?? "—"}</td><td className="px-4 py-3">{money(row.total_debit, row.currency)}</td><td className="px-4 py-3">{money(row.total_credit, row.currency)}</td><td className="px-4 py-3"><StatusBadge value={row.status} /></td><td className="px-4 py-3 text-right"><Link className="text-primary hover:underline" to={`/app/accounting/journals/${row.id}`}>Open</Link></td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function JournalFormPage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const navigate = useNavigate();
  const accounts = useQuery({
    queryKey: ["accounting", "accounts", org, "journal"],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/accounts?${qs(org, { limit: "500" })}`),
  });
  const postable = (accounts.data?.items ?? []).filter((row: Row) => row.allow_posting && row.is_active);
  const [meta, setMeta] = useState({ entry_date: today(), description: "", reference: "", currency: "", post_immediately: false });
  const [lines, setLines] = useState([
    { key: crypto.randomUUID(), account_id: "", description: "", debit: "0", credit: "0" },
    { key: crypto.randomUUID(), account_id: "", description: "", debit: "0", credit: "0" },
  ]);
  const [msg, setMsg] = useState("");
  const totals = useMemo(() => lines.reduce((acc, line) => ({ debit: acc.debit + Number(line.debit || 0), credit: acc.credit + Number(line.credit || 0) }), { debit: 0, credit: 0 }), [lines]);
  const balanced = totals.debit.toFixed(2) === totals.credit.toFixed(2) && totals.debit > 0;
  const create = useMutation({
    mutationFn: (payload: Row) => request<Row>(`/accounting/journal-entries?${qs(org)}`, { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: async (response) => { await qc.invalidateQueries({ queryKey: ["accounting"] }); navigate(`/app/accounting/journals/${response.entry.id}`); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!balanced) { setMsg("Debits must equal credits and be greater than zero."); return; }
    setMsg("");
    create.mutate({
      entry_date: meta.entry_date || undefined,
      branch_id: branchId ?? undefined,
      journal_type: "manual",
      description: meta.description || null,
      reference: meta.reference || null,
      currency: meta.currency || null,
      post_immediately: meta.post_immediately,
      lines: lines.map((line) => ({ account_id: line.account_id, description: line.description || null, debit: line.debit || "0", credit: line.credit || "0" })),
    });
  };
  const updateLine = (key: string, field: string, value: string) => setLines((current) => current.map((line) => line.key === key ? { ...line, [field]: value } : line));
  return <>
    <PageHeader eyebrow="Accounting" title="New journal entry" description="Create a balanced double-entry journal. Leave it as draft or post immediately." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/journals">Back</Link>} />
    <Panel className="p-5">
      <form className="grid gap-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-4">
          <Field label="Entry date" type="date" value={meta.entry_date} onChange={(value) => setMeta((current) => ({ ...current, entry_date: value }))} required />
          <Field label="Reference" value={meta.reference} onChange={(value) => setMeta((current) => ({ ...current, reference: value }))} />
          <Field label="Currency" value={meta.currency} onChange={(value) => setMeta((current) => ({ ...current, currency: value.toUpperCase() }))} />
          <label className="flex items-end gap-2 pb-2 text-xs font-medium"><input type="checkbox" checked={meta.post_immediately} onChange={(event) => setMeta((current) => ({ ...current, post_immediately: event.target.checked }))} />Post immediately</label>
        </div>
        <Field label="Description" value={meta.description} onChange={(value) => setMeta((current) => ({ ...current, description: value }))} />
        <datalist id="journal-accounts">{postable.map((row: Row) => <option key={row.id} value={row.id}>{row.code} · {row.name}</option>)}</datalist>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] text-left text-xs">
            <thead className="bg-muted/40 text-muted-foreground"><tr>{["Account", "Line description", "Debit", "Credit", ""].map((header) => <th key={header} className="px-3 py-2 font-semibold">{header}</th>)}</tr></thead>
            <tbody className="divide-y">
              {lines.map((line) => <tr key={line.key}>
                <td className="px-3 py-2"><input aria-label="Account" list="journal-accounts" className="h-9 w-full rounded-md border bg-background px-2 text-xs" value={line.account_id} onChange={(event) => updateLine(line.key, "account_id", event.target.value)} required /></td>
                <td className="px-3 py-2"><input aria-label="Line description" className="h-9 w-full rounded-md border bg-background px-2 text-xs" value={line.description} onChange={(event) => updateLine(line.key, "description", event.target.value)} /></td>
                <td className="px-3 py-2"><input aria-label="Debit" type="number" min="0" step="any" className="h-9 w-full rounded-md border bg-background px-2 text-xs" value={line.debit} onChange={(event) => updateLine(line.key, "debit", event.target.value)} onFocus={() => { if (Number(line.debit) !== 0) updateLine(line.key, "credit", "0"); }} /></td>
                <td className="px-3 py-2"><input aria-label="Credit" type="number" min="0" step="any" className="h-9 w-full rounded-md border bg-background px-2 text-xs" value={line.credit} onChange={(event) => updateLine(line.key, "credit", event.target.value)} onFocus={() => { if (Number(line.credit) !== 0) updateLine(line.key, "debit", "0"); }} /></td>
                <td className="px-3 py-2 text-right"><button type="button" className="text-muted-foreground hover:text-destructive" aria-label="Remove line" onClick={() => setLines((current) => current.length > 2 ? current.filter((item) => item.key !== line.key) : current)}><Trash2 className="size-4" /></button></td>
              </tr>)}
            </tbody>
            <tfoot className="bg-muted/20"><tr><td className="px-3 py-3 font-semibold" colSpan={2}>Totals</td><td className="px-3 py-3 font-semibold">{totals.debit.toFixed(2)}</td><td className="px-3 py-3 font-semibold">{totals.credit.toFixed(2)}</td><td /></tr></tfoot>
          </table>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" variant="outline" onClick={() => setLines((current) => [...current, { key: crypto.randomUUID(), account_id: "", description: "", debit: "0", credit: "0" }])}><Plus className="mr-2 size-4" />Add line</Button>
          <span className={`text-xs ${balanced ? "text-emerald-600 dark:text-emerald-400" : "text-muted-foreground"}`}>{balanced ? "Journal balances." : "Debits and credits must match."}</span>
          {msg && <span role="status" className="text-xs text-destructive">{msg}</span>}
          <Button className="ml-auto" disabled={create.isPending || !balanced}>{create.isPending ? "Saving…" : "Save journal"}</Button>
        </div>
      </form>
    </Panel>
  </>;
}

function JournalDetailPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const params = useParams();
  const qc = useQueryClient();
  const id = params.id;
  const [msg, setMsg] = useState("");
  const detail = useQuery({
    queryKey: ["accounting", "journal", org, id],
    enabled: Boolean(org) && Boolean(id),
    queryFn: () => request<Row>(`/accounting/journal-entries/${id}?${qs(org)}`),
  });
  const act = useMutation({
    mutationFn: (action: "post" | "reverse") => request<Row>(`/accounting/journal-entries/${id}/${action}?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMsg("Journal updated."); await qc.invalidateQueries({ queryKey: ["accounting"] }); await detail.refetch(); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  if (detail.isLoading) return <div className="p-8 text-sm text-muted-foreground">Loading journal…</div>;
  if (detail.isError) return <div role="alert" className="p-8 text-sm text-destructive">Could not load journal entry.</div>;
  const entry: Row = detail.data?.entry ?? {};
  const lines: Row[] = detail.data?.lines ?? [];
  return <>
    <PageHeader eyebrow="Accounting" title={`Journal ${entry.number ?? id}`} description="Posted journals feed the trial balance, ledger and statements."
      actions={<div className="flex gap-2"><Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/journals">Back</Link><Button variant="outline" onClick={() => void detail.refetch()}><RefreshCw className="mr-2 size-4" />Refresh</Button>{entry.status === "draft" && <Button onClick={() => act.mutate("post")} disabled={act.isPending}>Post</Button>}{entry.status === "posted" && <Button variant="outline" onClick={() => act.mutate("reverse")} disabled={act.isPending}>Reverse</Button>}</div>} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <Panel className="mb-5 p-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Meta label="Status"><StatusBadge value={entry.status ?? "draft"} /></Meta>
        <Meta label="Entry date">{entry.entry_date ?? "—"}</Meta>
        <Meta label="Type">{String(entry.journal_type ?? "manual").replaceAll("_", " ")}</Meta>
        <Meta label="Reference">{entry.reference ?? "—"}</Meta>
        <Meta label="Currency">{entry.currency ?? "USD"}</Meta>
        <Meta label="Description">{entry.description ?? "—"}</Meta>
        <Meta label="Total debit">{money(entry.total_debit, entry.currency)}</Meta>
        <Meta label="Total credit">{money(entry.total_credit, entry.currency)}</Meta>
        {entry.source_type && <Meta label="Source">{entry.source_type}</Meta>}
        {entry.posted_at && <Meta label="Posted at">{String(entry.posted_at).slice(0, 19).replace("T", " ")}</Meta>}
      </div>
    </Panel>
    <Panel title="Lines" description="Each line affects exactly one side of an account." className="overflow-hidden">
      <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["#", "Account", "Description", "Debit", "Credit"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{lines.map((line) => <tr key={line.id}><td className="px-4 py-3">{line.line_number}</td><td className="px-4 py-3">{line.account_code ? `${line.account_code} · ${line.account_name}` : line.account_id}</td><td className="px-4 py-3">{line.description ?? "—"}</td><td className="px-4 py-3">{money(line.debit, entry.currency)}</td><td className="px-4 py-3">{money(line.credit, entry.currency)}</td></tr>)}</tbody></table></div>
    </Panel>
  </>;
}

function ReportsOverview() {
  const reports = [
    ["Trial balance", "Confirm total debits equal total credits.", "/app/accounting/trial-balance", FileBarChart],
    ["General ledger", "Inspect movement and running balance per account.", "/app/accounting/ledger", Landmark],
    ["Profit & loss", "Revenue, expenses and net profit for a period.", "/app/accounting/profit-loss", ChartPie],
    ["Balance sheet", "Assets, liabilities and equity at a point in time.", "/app/accounting/balance-sheet", ArrowLeftRight],
    ["Cash flow", "Operating, investing and financing cash movements.", "/app/accounting/cash-flow", ArrowLeftRight],
    ["Receivables ageing", "Outstanding customer invoices by age bucket.", "/app/accounting/receivables", FileBarChart],
    ["Payables ageing", "Outstanding supplier bills by age bucket.", "/app/accounting/payables", FileBarChart],
    ["Tax summary", "Tax collected, tax paid and net tax position.", "/app/accounting/tax-summary", ChartPie],
    ["Journal report", "Journal headers, totals and export.", "/app/accounting/journal-report", BookOpen],
  ] as const;
  return <>
    <PageHeader eyebrow="Finance" title="Reports" description="Financial statements derived from posted journal entries." />
    <div className="grid gap-3 sm:grid-cols-2">{reports.map(([title, description, to, Icon]) => <QuickLink key={title} to={to} icon={Icon} title={title} description={description} />)}</div>
  </>;
}

function TrialBalancePage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [range, setRange] = useState({ from: "", to: "" });
  const report = useQuery({
    queryKey: ["accounting", "trial-balance", org, branchId, range.from, range.to],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/trial-balance?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null })}`),
  });
  const rows: Row[] = report.data?.rows ?? [];
  return <>
    <PageHeader eyebrow="Reports" title="Trial balance" description="Account balances from posted entries. Opening balances are included when configured." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">All reports</Link>} />
    <Panel className="overflow-hidden">
      <div className="flex flex-wrap items-end gap-3 border-b p-4"><Field label="From" type="date" value={range.from} onChange={(value) => setRange((current) => ({ ...current, from: value }))} /><Field label="To" type="date" value={range.to} onChange={(value) => setRange((current) => ({ ...current, to: value }))} /><span className={`pb-2 text-xs ${report.data?.balanced ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"}`}>{report.data ? (report.data.balanced ? "Balanced" : "Out of balance") : ""}</span></div>
      {report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No balances" description="Post journal entries to populate the trial balance." /> : <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Code", "Account", "Type", "Debit", "Credit", "Balance"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.account_id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3 capitalize">{row.account_type}</td><td className="px-4 py-3">{money(row.debit)}</td><td className="px-4 py-3">{money(row.credit)}</td><td className="px-4 py-3">{money(row.balance)}</td></tr>)}</tbody><tfoot className="bg-muted/20"><tr><td className="px-4 py-3 font-semibold" colSpan={3}>Totals</td><td className="px-4 py-3 font-semibold">{money(report.data?.total_debit)}</td><td className="px-4 py-3 font-semibold">{money(report.data?.total_credit)}</td><td /></tr></tfoot></table></div>}
    </Panel>
  </>;
}

function LedgerPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const accounts = useQuery({
    queryKey: ["accounting", "accounts", org, "ledger"],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/accounts?${qs(org, { limit: "500" })}`),
  });
  const [filters, setFilters] = useState({ account_id: "", from: "", to: "" });
  const report = useQuery({
    queryKey: ["accounting", "ledger", org, filters],
    enabled: Boolean(org) && Boolean(filters.account_id),
    queryFn: () => request<Row>(`/accounting/ledger?${qs(org, { account_id: filters.account_id, date_from: filters.from || null, date_to: filters.to || null })}`),
  });
  const rows: Row[] = report.data?.rows ?? [];
  return <>
    <PageHeader eyebrow="Reports" title="General ledger" description="Posted movements and running balance for a single account." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">All reports</Link>} />
    <Panel className="mb-5 p-4"><div className="flex flex-wrap items-end gap-3">
      <SelectField label="Account" value={filters.account_id} onChange={(value) => setFilters((current) => ({ ...current, account_id: value }))} options={[["", "Select account"], ...(accounts.data?.items ?? []).map((row: Row) => [row.id, `${row.code} · ${row.name}`] as [string, string])]} />
      <Field label="From" type="date" value={filters.from} onChange={(value) => setFilters((current) => ({ ...current, from: value }))} />
      <Field label="To" type="date" value={filters.to} onChange={(value) => setFilters((current) => ({ ...current, to: value }))} />
    </div></Panel>
    <Panel className="overflow-hidden">
      {!filters.account_id ? <EmptyState title="Select an account" description="Choose a ledger account to see its opening balance and movements." /> : report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Date", "Number", "Reference", "Description", "Debit", "Credit", "Balance"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y"><tr className="bg-muted/10"><td className="px-4 py-3" colSpan={6}>Opening balance</td><td className="px-4 py-3 font-medium">{money(report.data?.opening_balance)}</td></tr>{rows.map((row) => <tr key={row.entry_id + row.number}><td className="px-4 py-3">{row.entry_date}</td><td className="px-4 py-3">{row.number}</td><td className="px-4 py-3">{row.reference ?? "—"}</td><td className="px-4 py-3">{row.description ?? "—"}</td><td className="px-4 py-3">{money(row.debit)}</td><td className="px-4 py-3">{money(row.credit)}</td><td className="px-4 py-3 font-medium">{money(row.balance)}</td></tr>)}{rows.length === 0 && <tr><td className="px-4 py-6 text-center text-muted-foreground" colSpan={7}>No movements in this period.</td></tr>}</tbody><tfoot className="bg-muted/20"><tr><td className="px-4 py-3 font-semibold" colSpan={6}>Closing balance</td><td className="px-4 py-3 font-semibold">{money(report.data?.closing_balance)}</td></tr></tfoot></table></div>}
    </Panel>
  </>;
}

function ProfitLossPage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const report = useQuery({
    queryKey: ["accounting", "profit-loss", org, branchId, range],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/reports/profit-loss?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null })}`),
  });
  const revenue: Row[] = report.data?.revenue ?? [];
  const expenses: Row[] = report.data?.expenses ?? [];
  return <>
    <PageHeader eyebrow="Reports" title="Profit & loss" description="Revenue and expenses for the selected period, excluding unposted journals." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">All reports</Link>} />
    <Panel className="mb-5 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="From" type="date" value={range.from} onChange={(value) => setRange((current) => ({ ...current, from: value }))} /><Field label="To" type="date" value={range.to} onChange={(value) => setRange((current) => ({ ...current, to: value }))} /></div></Panel>
    {report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <div className="grid gap-4 lg:grid-cols-2">
      <StatementTable title="Revenue" rows={revenue} total={report.data?.total_revenue} />
      <StatementTable title="Expenses" rows={expenses} total={report.data?.total_expenses} />
      <Panel className="p-5 lg:col-span-2"><div className="flex items-center justify-between"><span className="text-sm font-medium">Net profit</span><span className="text-xl font-semibold">{money(report.data?.net_profit)}</span></div></Panel>
    </div>}
  </>;
}

function BalanceSheetPage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [asOf, setAsOf] = useState(today());
  const report = useQuery({
    queryKey: ["accounting", "balance-sheet", org, branchId, asOf],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/accounting/reports/balance-sheet?${qs(org, { branch_id: branchId, as_of: asOf || null })}`),
  });
  return <>
    <PageHeader eyebrow="Reports" title="Balance sheet" description="Assets, liabilities and equity including current period earnings." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/accounting/reports">All reports</Link>} />
    <Panel className="mb-5 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="As of" type="date" value={asOf} onChange={setAsOf} /><span className={`pb-2 text-xs ${report.data?.balanced ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"}`}>{report.data ? (report.data.balanced ? "Balanced" : "Out of balance") : ""}</span></div></Panel>
    {report.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : <div className="grid gap-4 lg:grid-cols-2">
      <StatementTable title="Assets" rows={report.data?.assets ?? []} total={report.data?.total_assets} />
      <div className="grid gap-4">
        <StatementTable title="Liabilities" rows={report.data?.liabilities ?? []} total={report.data?.total_liabilities} />
        <StatementTable title="Equity" rows={report.data?.equity ?? []} total={report.data?.total_equity} />
      </div>
      <Panel className="p-5 lg:col-span-2"><div className="grid gap-3 text-sm sm:grid-cols-3"><Metric label="Total assets" value={money(report.data?.total_assets)} /><Metric label="Total liabilities" value={money(report.data?.total_liabilities)} /><Metric label="Total equity" value={money(report.data?.total_equity)} /></div></Panel>
    </div>}
  </>;
}

function StatementTable({ title, rows, total }: { title: string; rows: Row[]; total: unknown }) {
  return <Panel title={title} className="overflow-hidden">
    {rows.length === 0 ? <EmptyState title={`No ${title.toLowerCase()}`} description="No posted account balances for this period." /> : <table className="w-full text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr><th className="px-4 py-3 font-semibold">Code</th><th className="px-4 py-3 font-semibold">Account</th><th className="px-4 py-3 text-right font-semibold">Amount</th></tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={`${row.code}-${row.name}`}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3 text-right">{money(row.amount)}</td></tr>)}</tbody><tfoot className="bg-muted/20"><tr><td className="px-4 py-3 font-semibold" colSpan={2}>Total</td><td className="px-4 py-3 text-right font-semibold">{money(total)}</td></tr></tfoot></table>}
  </Panel>;
}

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">{label}</p><div className="mt-1 text-sm">{children}</div></div>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-lg border bg-muted/10 p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-lg font-semibold">{value}</p></div>;
}

function Field({ label, value, onChange, required = false, type = "text" }: { label: string; value: string; onChange: (value: string) => void; required?: boolean; type?: string }) {
  return <label className="text-xs font-medium">{label}<input className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" type={type} value={value} onChange={(event) => onChange(event.target.value)} required={required} min={type === "number" ? "0" : undefined} step={type === "number" ? "any" : undefined} /></label>;
}

function SelectField({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: Array<string | [string, string]> }) {
  return <label className="text-xs font-medium">{label}<select className="mt-1 block h-10 w-full rounded-md border bg-background px-3 text-sm font-normal" value={value} onChange={(event) => onChange(event.target.value)}>{options.map((option) => { const [optionValue, optionLabel] = Array.isArray(option) ? option : [option, option]; return <option key={optionValue} value={optionValue}>{optionLabel}</option>; })}</select></label>;
}
