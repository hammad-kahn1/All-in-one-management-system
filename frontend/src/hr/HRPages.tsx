import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge, Metric } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";
import { Search, Plus, Trash2, Edit, RefreshCw, Download, AlertCircle, CheckCircle, XCircle, Mail, MailWarning, MailCheck, Sync, Volume2, Shield, Clock } from "lucide-react";
import type { Row } from "@/types";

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

const SYSTEM_ROLES = [
  "accounts_receivable", "accounts_payable", "cash", "bank", "sales_revenue",
  "tax_payable", "tax_receivable", "inventory", "cost_of_goods_sold", "purchases",
  "general_expense", "retained_earnings", "opening_balance_equity", "payroll_expense", "payroll_payable", "payroll_deductions_payable",
];

export type HRPageKind =
  | "dashboard" | "employees" | "employee-new" | "employee-edit" | "departments"
  | "attendance" | "leave" | "leave-new" | "leave-detail" | "payroll"
  | "payslips" | "loans" | "self-service" | "reports" | "notifications";

export function HRPage({ page }: { page: HRPageKind }) {
  if (page === "dashboard") return <HRDashboard />;
  if (page === "employees") return <EmployeesPage />;
  if (page === "employee-new" || page === "employee-edit") return <EmployeeFormPage mode={page === "account-edit" ? "edit" : "create"} />;
  if (page === "departments") return <DepartmentsPage />;
  if (page === "attendance") return <AttendancePage />;
  if (page === "leave" || page === "leave-new") return <LeaveFormPage mode={page === "leave-edit" ? "edit" : "create"} />;
  if (page === "leave-detail") return <LeaveDetailPage />;
  if (page === "payroll") return <PayrollPage />;
  if (page === "payslips") return <PayslipsPage />;
  if (page === "loans") return <LoansPage />;
  if (page === "self-service") return <SelfServicePage />;
  if (page === "reports") return <ReportsPage />;
  if (page === "notifications") return <NotificationsPage />;
  return <HRDashboard />;
}

function HRDashboard() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const summary = useQuery({
    queryKey: ["hr", "summary", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/summary?${qs(org)}`),
  });
  const cards: Array<[string, string, unknown]> = [
    ["Employees", "Active employees", summary.data?.employees ?? 0],
    ["Departments", "Organization units", summary.data?.departments ?? 0],
    ["Leave requests", "Pending approval", summary.data?.leave_requests ?? 0],
    ["Payroll", "Monthly processing", summary.data?.payroll_runs ?? 0],
  ];
  return <>
    <PageHeader eyebrow="HR" title="HR & Payroll overview" description="Employee records, attendance, leave and payroll management.">
      {hasPermission("hr.departments.manage", organizationId) && <Button onClick={() => qc.invalidateQueries({ queryKey: ["hr"] })}>...</Button>}
    </PageHeader>
    {summary.isError && <p role="alert" className="mb-3 text-sm text-destructive">Could not load HR summary.</p>}
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {cards.map(([label, hint, value]) => <Panel key={label} className="p-5"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-2 text-xl font-semibold">{value === undefined || value === null ? "—" : String(value)}</p><p className="mt-1 text-[11px] text-muted-foreground">{hint}</p></Panel>)}
    </div>
    <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <QuickLink to="/app/hr/employees" icon={Users} title="Employees" description="Browse and maintain employee records." />
      <QuickLink to="/app/hr/departments" icon={Building2} title="Departments" description="Organization units and structure." />
      <QuickLink to="/app/hr/attendance" icon={CalendarDays} title="Attendance" description="Check-in, check-out and working hours." />
      <QuickLink to="/app/hr/leave" icon={CalendarDays} title="Leave management" description="Leave applications, approval and history." />
      <QuickLink to="/app/hr/payroll" icon={CreditCard} title="Payroll" description="Monthly payroll processing and payslips." />
      <QuickLink to="/app/hr/loans" icon={Trash2} title="Employee loans" description="Salary advances and loan repayments." />
      <QuickLink to="/app/hr/self-service" icon={User} title="My profile" description="View your profile, payslips and leave balances." />
      <QuickLink to="/app/hr/reports" icon={ChartPie} title="Reports" description="Business reports and analytics." />
      <QuickLink to="/app/hr/notifications" icon={Bell} title="Notifications" description="In-app alerts and reminders." />
    </div>
  </>;
}

function QuickLink({ to, icon: Icon, title, description }: { to: string; icon: typeof Users; title: string; description: string }) {
  return <Link to={to} className="flex items-start gap-3 rounded-xl border bg-card p-4 transition hover:bg-muted/30">
    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span>
    <span><span className="block text-sm font-medium">{title}</span><span className="mt-0.5 block text-xs text-muted-foreground">{description}</span></span>
  </Link>;
}

function ReportsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [view, setView] = useState("overview");
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const canManage = Boolean(organizationId && hasPermission("reports.export", organizationId));

  const overview = useQuery({
    queryKey: ["hr", "reports", "overview", org, range],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/management/{org}/dashboard/overview?${qs(org, { branch_id: undefined, date_from: range.from || null, date_to: range.to || null })}`.replace("{org}", org)),
  });

  const reports = [
    ["Sales summary", "Total sales, invoiced amounts, and receivables", "/api/v1/sales/reports/summary"],
    ["Purchase summary", "Total purchases, outstanding bills, and payables", "/api/v1/purchasing/reports/supplier-performance"],
    ["Inventory valuation", "Current inventory value and stock levels", "/api/v1/inventory/inventory-valuation"],
    ["Receivables aging", "Customer outstanding balances by age bucket", "/api/v1/accounting/reports/receivables/aging"],
    ["Payables aging", "Supplier outstanding balances by age bucket", "/api/v1/accounting/reports/payables/aging"],
    ["Cash flow", "Cash and bank movements derived from posted entries", "/api/v1/accounting/reports/cash-flow"],
    ["Profit & loss", "Revenue, expenses and net profit for a period", "/api/v1/accounting/reports/profit-loss"],
    ["Balance sheet", "Assets, liabilities and equity at a point in time", "/api/v1/accounting/reports/balance-sheet"],
  ];

  return <>
    <PageHeader eyebrow="HR" title="Reports & Analytics" description="Business reports and analytics derived from system data.">
      {canManage && <Button variant="outline" onClick={() => window.open(`/accounting/reports/profit-loss?${qs(org, { format: "csv" })}`, "_blank")}><Download className="mr-2 size-4" />CSV</Button> : undefined}
    </PageHeader>
    <div className="grid gap-4 mb-4">
      <div className="flex flex-wrap gap-2">
        {[ "overview", "sales", "purchases", "inventory", "receivables", "payables", "cash-flow", "p&l", "balance-sheet" ].map((key) => (
          <Button key={key} variant={view === key ? "default" : "outline"} onClick={() => setView(key)} className="flex-1">{key === "overview" ? "Overview" : key.replaceAll("-", " ")}</Button>
        ))}
      </div>
    </div>

    {view === "overview" && <OverviewReport />}
    {view !== "overview" && <ReportsList reports={reports} /> }
  </>;
}

function OverviewReport() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const canManage = Boolean(organizationId && hasPermission("reports.export", organizationId));

  if (!overview.data) return <EmptyState title="Loading overview" description="Loading dashboard data…"/>;

  const data = overview.data;
  const totalSales = data.total_sales ?? 0;
  const totalPurchases = data.total_purchases ?? 0;
  const revenue = data.revenue?.value ?? 0;
  const expenses = data.expenses?.value ?? 0;
  const netProfit = data.net_profit?.value ?? 0;
  const activeCustomers = data.active_customers?.value ?? 0;
  const activeSuppliers = data.active_suppliers?.value ?? 0;
  const activeEmployees = data.active_employees?.value ?? 0;
  const inventoryItems = data.inventory_items?.value ?? 0;
  const monthlyPerformance = data.monthly_performance ?? [];

  return <>
    <PageHeader eyebrow="Reports" title="Dashboard Overview" description="Key business metrics and analytics.">
      {canManage && <Button variant="outline" onClick={() => window.open(`/accounting/reports/profit-loss?${qs(org, { format: "csv" })}}`, "_blank")}>CSV</Button>}
    </PageHeader>
    <div className="grid gap-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="Total sales" value={money(totalSales)} />
        <Metric label="Total purchases" value={money(totalPurchases)} />
        <Metric label="Revenue (month)" value={money(revenue)} />
        <Metric label="Expenses (month)" value={money(expenses)} />
        <Metric label="Net profit (month)" value={money(netProfit)} />
        <Metric label="Active customers" value={String(activeCustomers)} />
        <Metric label="Active suppliers" value={String(activeSuppliers)} />
        <Metric label="Active employees" value={String(activeEmployees)} />
        <Metric label="Inventory items" value={String(inventoryItems)} />
      </div>
      {monthlyPerformance.length > 0 && <Panel title="Monthly performance (6 months)" className="p-4">
        <TableShell headers={["Period", "Revenue", "Expenses"]} empty="No monthly data available.">
          {monthlyPerformance.map((row: Row) => (
            <tr key={`${row.period}-${row.revenue}`}>
              <td className="px-4 py-3">{row.period}</td>
              <td className="px-4 py-3">{money(row.revenue)}</td>
              <td className="px-4 py-3">{money(row.expenses)}</td>
            </tr>
          ))}
        </TableShell>
      </Panel>}
    </Panel>}
  </>;
}

function ReportsList({ reports }: { reports: [string, string, string][] }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const canManage = Boolean(organizationId && hasPermission("reports.export", organizationId));

  const reportData = useMemo(() => {
    const results: Record<string, Row> = {};
    for (const [title, description, endpoint] of reports) {
      try {
        // Skip external endpoints for now, use placeholder
        results[title] = { title, description, placeholder: true };
      } catch {
        results[title] = { title, description, placeholder: true };
      }
    }
    return results;
  }, [reports]);

  return <>
    <PageHeader eyebrow="Reports" title="Business Reports" description="Available reports and exports.">
      {canManage && <Button variant="outline" onClick={() => window.open(`/accounting/reports/profit-loss?${qs(org, { format: "csv" })}}`, "_blank")}>CSV Export</Button>}
    </PageHeader>
    <div className="grid gap-4">
      {reports.map(([title, description,]) => <Panel key={title} className="p-4">
        <div className="text-sm text-muted-foreground">{description}</div>
        <p className="mt-2 text-sm">{title}</p>
        <p className="mt-1 text-xs text-muted-foreground">Preview not available in this view. Export via the accounting module.</p>
      </Panel>)}
    </div>
  </>;
}

function NotificationsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [filter, setFilter] = useState("all");
  const canManage = Boolean(organizationId && hasPermission("notifications.manage", organizationId));

  const notifications = useQuery({
    queryKey: ["hr", "notifications", org, filter],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/api/v1/notification?${qs(org, { is_read: filter === "read" ? "true" : filter === "unread" ? "false" : undefined, limit: "200" })}`),
  });

  const rows: Row[] = useMemo(() => (notifications.data?.items ?? []).filter((row: Row) =>
    filter === "all" || row.is_read === (filter === "read"),
  ), [notifications.data, filter]);

  return <>
    <PageHeader eyebrow="HR" title="Notifications" description="In-app notifications and alerts.">
      <div className="flex gap-2">
        <Button variant={filter === "all" ? "default" : "outline"} onClick={() => setFilter("all")}>All</Button>
        <Button variant={filter === "unread" ? "default" : "outline"} onClick={() => setFilter("unread")}>Unread</Button>
        <Button variant={filter === "read" ? "default" : "outline"} onClick={() => setFilter("read")}>Read</Button>
        {canManage && <Button variant="outline" onClick={() => window.open(`/accounting/reports/profit-loss?${qs(org, { format: "csv" })}`, "_blank")}>CSV</Button>}
      </div>
    </PageHeader>
    <div className="grid gap-3">
      {rows.length === 0 ? <EmptyState title="No notifications" description="No notifications found matching your filter." /> : <div className="overflow-x-auto">
        <table className="w-full min-w-[600px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Time", "Type", "Title", "Status", "Action"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row, index) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 text-sm text-muted-foreground">{row.created_at ? String(row.created_at).slice(0, 16) : "—"}</td><td className="px-4 py-3 capitalize">{row.type ?? "—"}</td><td className="px-4 py-3 line-clamp-2">{row.title ?? "—"}</td><td className="px-4 py-3 capitalize"><StatusBadge value={row.is_read ? "read" : "unread"} /></td><td className="px-4 py-3 text-right">{canManage && <Button size="sm" variant="outline" onClick={() => void qc.invalidateQueries({ queryKey: ["hr"] })}>Refresh</Button>}</td></tr>)}</tbody></table>
      </div>}
    </div>
    {canManage && rows.length > 0 && <Panel title="Mark all as read" className="p-4">
      <Button onClick={() => void qc.invalidateQueries({ queryKey: ["hr"] })}>Mark all as read</Button>
    </Panel>}
  </>;
}