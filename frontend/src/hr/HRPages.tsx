import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";

type Row = Record<string, any>;

export type HRPageKind =
  | "dashboard"
  | "employees"
  | "employee-new"
  | "employee-edit"
  | "departments"
  | "attendance"
  | "leave"
  | "leave-new"
  | "leave-detail"
  | "payroll"
  | "payslips"
  | "loans"
  | "self-service"
  | "reports"
  | "notifications";

const sections = [
  ["dashboard", "HR dashboard"],
  ["employees", "Employees"],
  ["departments", "Departments"],
  ["attendance", "Attendance"],
  ["leave", "Leave management"],
  ["payroll", "Payroll"],
  ["loans", "Advances and loans"],
  ["self-service", "My profile"],
  ["reports", "Reports"],
  ["notifications", "Notifications"],
] as const;

const money = (value: unknown, currency = "USD") =>
  `${currency} ${Number(value ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const qs = (org: string, extra?: Record<string, string | null | undefined>) => {
  const params = new URLSearchParams({ organization_id: org });
  Object.entries(extra ?? {}).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  return params.toString();
};

export function HRPage({ page = "dashboard" }: { page?: HRPageKind }) {
  if (page === "reports") return <ReportsPage />;
  if (page === "notifications") return <NotificationsPage />;
  return <HRSectionPage page={page} />;
}

function HRSectionPage({ page }: { page: HRPageKind }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const [search, setSearch] = useState("");
  const section = sections.find(([key]) => key === page) ?? sections[0];
  const endpoint =
    page === "employees" || page === "employee-new" || page === "employee-edit"
      ? "employees"
      : page === "departments"
        ? "departments"
        : page === "attendance"
          ? "attendance"
          : page === "leave" || page === "leave-new" || page === "leave-detail"
            ? "leave-requests"
            : page === "payroll" || page === "payslips"
              ? "payroll-runs"
              : page === "loans"
                ? "loans"
                : null;
  const query = useQuery({
    queryKey: ["hr", organizationId, endpoint, search],
    queryFn: () =>
      request<{
        items?: Row[];
        total?: number;
        employee?: Row;
        attendance?: Row[];
        leave_requests?: Row[];
        payslips?: Row[];
      }>(
        `/hr/${endpoint ?? "self"}?organization_id=${organizationId}${
          endpoint === "employees" && search ? `&search=${encodeURIComponent(search)}` : ""
        }`,
      ),
    enabled: Boolean(organizationId),
  });
  const rows = useMemo(() => (endpoint ? query.data?.items ?? [] : []), [endpoint, query.data]);
  const title = section[1];

  return (
    <main className="mx-auto w-full max-w-7xl space-y-6 p-4 md:p-8">
      <header>
        <p className="text-sm text-muted-foreground">People operations</p>
        <h1 className="mt-1 text-2xl font-semibold">{title}</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Employee records, attendance, leave, and payroll for this organization.
        </p>
      </header>
      <nav aria-label="HR pages" className="flex flex-wrap gap-2">
        {sections.map(([key, label]) => (
          <Link
            key={key}
            to={`/app/hr${key === "dashboard" ? "" : `/${key}`}`}
            className={`rounded-lg border px-3 py-2 text-sm ${
              key === page ? "bg-primary text-primary-foreground" : "hover:bg-muted"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
      {endpoint === "employees" && (
        <label className="block max-w-sm">
          <span className="mb-1 block text-sm font-medium">Search employees</span>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Name, email, or employee number"
            className="w-full rounded-lg border bg-background px-3 py-2"
          />
        </label>
      )}
      {query.isLoading && (
        <p role="status" className="rounded-xl border p-6 text-sm text-muted-foreground">
          Loading {title.toLowerCase()}…
        </p>
      )}
      {query.isError && (
        <p role="alert" className="rounded-xl border border-destructive/40 p-6 text-sm">
          Could not load this HR information. Check your access and try again.
        </p>
      )}
      {query.isSuccess && (
        <section className="overflow-x-auto rounded-xl border bg-card">
          {endpoint ? (
            rows.length ? (
              <table className="w-full min-w-[600px] text-left text-sm">
                <thead className="border-b bg-muted/50">
                  <tr>
                    {Object.keys(rows[0])
                      .filter((key) => !["documents", "emergency_contact", "details", "repayments", "allowances", "deductions"].includes(key))
                      .slice(0, 7)
                      .map((key) => (
                        <th key={key} className="px-4 py-3 font-medium capitalize">
                          {key.replaceAll("_", " ")}
                        </th>
                      ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, index) => (
                    <tr key={String(row.id ?? index)} className="border-b last:border-0">
                      {Object.entries(row)
                        .filter(([key]) => !["documents", "emergency_contact", "details", "repayments", "allowances", "deductions"].includes(key))
                        .slice(0, 7)
                        .map(([key, value]) => (
                          <td key={key} className="px-4 py-3">
                            {value == null ? "—" : String(value)}
                          </td>
                        ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="p-6 text-sm text-muted-foreground">No {title.toLowerCase()} records yet.</p>
            )
          ) : (
            <div className="grid gap-4 p-5 md:grid-cols-3">
              <Summary label="Attendance entries" value={query.data?.attendance?.length ?? 0} />
              <Summary label="Leave requests" value={query.data?.leave_requests?.length ?? 0} />
              <Summary label="Finalized payslips" value={query.data?.payslips?.length ?? 0} />
              <p className="text-sm text-muted-foreground md:col-span-3">
                Your profile and payroll details are visible only to your linked employee account.
              </p>
            </div>
          )}
        </section>
      )}
      {page === "dashboard" && (
        <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {sections.slice(1).map(([key, label]) => (
            <Link key={key} to={`/app/hr/${key}`} className="rounded-xl border bg-card p-5 transition hover:bg-muted/50">
              <h2 className="font-medium">{label}</h2>
              <p className="mt-2 text-sm text-muted-foreground">Open {label.toLowerCase()} workspace</p>
            </Link>
          ))}
        </section>
      )}
      {page === "payroll" && (
        <p className="text-xs text-muted-foreground">
          Payroll creation, approval, and finalization are available through the protected HR API. Configure payroll accounting accounts before finalizing.
        </p>
      )}
    </main>
  );
}

function Summary({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border p-4">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="mt-2 text-2xl font-semibold">{value}</p>
    </div>
  );
}

function ReportsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const [view, setView] = useState("overview");
  const canManage = Boolean(organizationId && hasPermission("reports.export", organizationId));

  const overview = useQuery({
    queryKey: ["hr", "reports", "overview", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/organizations/${org}/dashboard/overview`),
  });

  const reports: Array<[string, string]> = [
    ["Sales summary", "Total sales, invoiced amounts, and receivables"],
    ["Purchase summary", "Total purchases, outstanding bills, and payables"],
    ["Inventory valuation", "Current inventory value and stock levels"],
    ["Receivables aging", "Customer outstanding balances by age bucket"],
    ["Payables aging", "Supplier outstanding balances by age bucket"],
    ["Cash flow", "Cash and bank movements derived from posted entries"],
    ["Profit & loss", "Revenue, expenses and net profit for a period"],
    ["Balance sheet", "Assets, liabilities and equity at a point in time"],
  ];

  const metrics = overview.data?.metrics ?? {};

  return (
    <main className="mx-auto w-full max-w-7xl space-y-6 p-4 md:p-8">
      <PageHeader
        eyebrow="HR"
        title="Reports & Analytics"
        description="Business reports and analytics derived from system data."
        actions={
          canManage ? (
            <Button variant="outline" onClick={() => window.open(`/api/v1/accounting/reports/profit-loss?${qs(org, { format: "csv" })}`, "_blank")}>
              <Download className="mr-2 size-4" />
              CSV
            </Button>
          ) : undefined
        }
      />
      <div className="flex flex-wrap gap-2">
        {["overview", "all"].map((key) => (
          <Button key={key} variant={view === key ? "default" : "outline"} onClick={() => setView(key)}>
            {key === "overview" ? "Overview" : "All Reports"}
          </Button>
        ))}
      </div>
      {view === "overview" ? (
        overview.isLoading ? (
          <EmptyState title="Loading overview" description="Loading dashboard data…" />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Summary label="Total sales" value={Number(metrics.total_sales?.value ?? 0)} />
            <Summary label="Total purchases" value={Number(metrics.total_purchases?.value ?? 0)} />
            <div className="rounded-lg border p-4">
              <p className="text-sm text-muted-foreground">Revenue (month)</p>
              <p className="mt-2 text-2xl font-semibold">{money(metrics.revenue?.value)}</p>
            </div>
            <div className="rounded-lg border p-4">
              <p className="text-sm text-muted-foreground">Net profit (month)</p>
              <p className="mt-2 text-2xl font-semibold">{money(metrics.net_profit?.value)}</p>
            </div>
          </div>
        )
      ) : (
        <div className="grid gap-4">
          {reports.map(([title, description]) => (
            <Panel key={title} className="p-4">
              <p className="text-sm font-medium">{title}</p>
              <p className="mt-1 text-sm text-muted-foreground">{description}</p>
            </Panel>
          ))}
        </div>
      )}
    </main>
  );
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
    queryFn: () =>
      request<Row>(
        `/notification?${qs(org, {
          is_read: filter === "read" ? "true" : filter === "unread" ? "false" : undefined,
          limit: "200",
        })}`,
      ),
  });

  const rows: Row[] = useMemo(
    () => (notifications.data?.items ?? []).filter((row: Row) => filter === "all" || row.is_read === (filter === "read")),
    [notifications.data, filter],
  );

  return (
    <main className="mx-auto w-full max-w-7xl space-y-6 p-4 md:p-8">
      <PageHeader
        eyebrow="HR"
        title="Notifications"
        description="In-app notifications and alerts."
        actions={
          <div className="flex gap-2">
            <Button variant={filter === "all" ? "default" : "outline"} onClick={() => setFilter("all")}>All</Button>
            <Button variant={filter === "unread" ? "default" : "outline"} onClick={() => setFilter("unread")}>Unread</Button>
            <Button variant={filter === "read" ? "default" : "outline"} onClick={() => setFilter("read")}>Read</Button>
          </div>
        }
      />
      {rows.length === 0 ? (
        <EmptyState title="No notifications" description="No notifications found matching your filter." />
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full min-w-[600px] text-left text-xs">
            <thead className="bg-muted/40 text-muted-foreground">
              <tr>
                {["Time", "Type", "Title", "Status", "Action"].map((header) => (
                  <th key={header} className="px-4 py-3 font-semibold">{header}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((row) => (
                <tr key={String(row.id)} className="hover:bg-muted/20">
                  <td className="px-4 py-3 text-sm text-muted-foreground">
                    {row.created_at ? String(row.created_at).slice(0, 16) : "—"}
                  </td>
                  <td className="px-4 py-3 capitalize">{row.type ?? "—"}</td>
                  <td className="px-4 py-3">{row.title ?? "—"}</td>
                  <td className="px-4 py-3 capitalize">
                    <StatusBadge value={row.is_read ? "read" : "unread"} />
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canManage && (
                      <Button size="sm" variant="outline" onClick={() => void qc.invalidateQueries({ queryKey: ["hr"] })}>
                        Refresh
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
