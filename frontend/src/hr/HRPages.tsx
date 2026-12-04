import { useMemo, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel, StatusBadge, Metric } from "@/dashboard/components/AdminUI";
import { Button } from "@/components/ui/button";
import { Search, Plus, Trash2, Edit, RefreshCw, Download } from "lucide-react";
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
  | "payslips" | "loans" | "self-service";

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
      <QuickLink to="/app/hr/accounts" icon={Wallet} title="Chart of accounts" description="Browse and maintain ledger accounts." />
      <QuickLink to="/app/hr/employees" icon={Users} title="Employees" description="Browse and maintain employee records." />
      <QuickLink to="/app/hr/departments" icon={Building2} title="Departments" description="Organization units and structure." />
      <QuickLink to="/app/hr/attendance" icon={CalendarDays} title="Attendance" description="Check-in, check-out and working hours." />
      <QuickLink to="/app/hr/leave" icon={CalendarDays} title="Leave management" description="Leave applications, approval and history." />
      <QuickLink to="/app/hr/payroll" icon={CreditCard} title="Payroll" description="Monthly payroll processing and payslips." />
      <QuickLink to="/app/hr/loans" icon={Trash2} title="Employee loans" description="Salary advances and loan repayments." />
      <QuickLink to="/app/hr/self-service" icon={User} title="My profile" description="View your profile, payslips and leave balances." />
    </div>
  </>;
}

function QuickLink({ to, icon: Icon, title, description }: { to: string; icon: typeof Users; title: string; description: string }) {
  return <Link to={to} className="flex items-start gap-3 rounded-xl border bg-card p-4 transition hover:bg-muted/30">
    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span>
    <span><span className="block text-sm font-medium">{title}</span><span className="mt-0.5 block text-xs text-muted-foreground">{description}</span></span>
  </Link>;
}

function EmployeesPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [msg, setMsg] = useState("");
  const canManage = Boolean(organizationId && hasPermission("employees.manage", organizationId));
  const employees = useQuery({
    queryKey: ["hr", "employees", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/employees?${qs(org, { limit: "500" })}`),
  });
  const rows: Row[] = useMemo(() => (employees.data?.items ?? []).filter((row: Row) =>
    `${row.employee_number ?? ""} ${row.first_name ?? ""} ${row.last_name ?? ""}`.toLowerCase().includes(search.toLowerCase())), [employees.data, search]);
  return <>
    <PageHeader eyebrow="HR" title="Employees" description="Employee records, organizational structure and employment status." actions={canManage ? <div className="flex gap-2"><Button variant="outline" onClick={() => setup.mutate()} disabled={setup.isPending}><Plus className="mr-2 size-4" />New employee</Button><Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to="/app/hr/employees/new"><Plus className="mr-2 size-4" />New account</Link></div> : undefined} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <Panel className="overflow-hidden">
      <div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search employees" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by name, email or employee number…" /></div>
        <div className="flex items-center gap-3 text-xs text-muted-foreground"><Link className="text-primary hover:underline" to="/app/hr/departments">Departments</Link><span>{employees.data?.total ?? rows.length} employees</span></div>
      </div>
      {employees.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : employees.isError ? <div role="alert" className="p-8 text-sm text-destructive">Could not load employees.</div> : rows.length === 0 ? <EmptyState title="No employees yet" description="Create your first employee record or import from CSV." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Employee ID", "Name", "Email", "Department", "Designation", "Status", ""].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 font-mono">{row.employee_number}</td><td className="px-4 py-3">{row.first_name} {row.last_name}</td><td className="px-4 py-3">{row.email ?? "—"}</td><td className="px-4 py-3 capitalize">{row.department_name ?? "—"}</td><td className="px-4 py-3 capitalize">{row.designation ?? "—"}</td><td className="px-4 py-3">{row.status}</td><td className="px-4 py-3 text-right">{canManage && <span className="inline-flex gap-3"><Link className="text-primary hover:underline" to={`/app/hr/employees/${row.id}/edit`}>Edit</Link>{row.status !== "active" && <button className="text-destructive hover:underline" onClick={() => remove.mutate(row.id)} disabled={remove.isPending}>Delete</button>}</span>}</td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function DepartmentsPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const [form, setForm] = useState({ code: "", name: "", description: "" });
  const [msg, setMsg] = useState("");
  const canManage = Boolean(organizationId && hasPermission("hr.departments.manage", organizationId));
  const departments = useQuery({
    queryKey: ["hr", "departments", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/departments?${qs(org, { include_inactive: "true" })}`),
  });
  const rows: Row[] = departments.data?.items ?? [];
  return <>
    <PageHeader eyebrow="HR" title="Departments" description="Organization units and structural groups." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/hr/employees">Back to employees</Link>} />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
      <Panel title="Categories" description="Departments are scoped to this organization.">
        {departments.isLoading ? <div className="p-6 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No departments" description="Create a department to organize your workforce." /> : <table className="w-full text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Code", "Name", "Status"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id}><td className="px-4 py-3 font-mono">{row.code}</td><td className="px-4 py-3">{row.name}</td><td className="px-4 py-3"><StatusBadge value={row.is_active ? "active" : "inactive"} /></td></tr>)}</tbody></table>}
      </Panel>
      {canManage && <Panel title="New department" description="Provide a unique code and display name." className="p-5">
        <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); setMsg(""); qc.invalidateQueries({ queryKey: ["hr"] }); }}>
          <Field label="Code" value={form.code} onChange={(value) => setForm((current) => ({ ...current, code: value }))} required />
          <Field label="Name" value={form.name} onChange={(value) => setForm((current) => ({ ...current, name: value }))} required />
          <Field label="Description" value={form.description} onChange={(value) => setForm((current) => ({ ...current, description: value }))} />
          <Button disabled={create.isPending}>{create.isPending ? "Saving…" : "Create department"}</Button>
        </form>
      </Panel>}
    </div>
  </>;
}

function EmployeeFormPage({ mode }: { mode: "create" | "edit" }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const params = useParams();
  const navigate = useNavigate();
  const id = params.id;
  const detail = useQuery({
    queryKey: ["hr", "employee", org, id],
    enabled: mode === "edit" && Boolean(org) && Boolean(id),
    queryFn: () => request<Row>(`/hr/employees/${id}?${qs(org)}`),
  });
  const departments = useQuery({
    queryKey: ["hr", "departments", org, "form"],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/departments?${qs(org)}`),
  });
  const [msg, setMsg] = useState("");
  const save = useMutation({
    mutationFn: (payload: Row) => request<Row>(`/hr/employees${mode === "edit" ? `/${id}` : ""}?${qs(org)}`, { method: mode === "edit" ? "PUT" : "POST", body: JSON.stringify(payload) }),
    onSuccess: async (row) => { await qc.invalidateQueries({ queryKey: ["hr"] }); navigate(`/app/hr/employees/${row.id}/edit`); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  if (mode === "edit" && detail.isLoading) return <div className="p-8 text-sm text-muted-foreground">Loading employee…</div>;
  if (mode === "edit" && detail.isError) return <div role="alert" className="p-8 text-sm text-destructive">Could not load employee.</div>;
  const initial = mode === "edit" ? detail.data : undefined;
  return <>
    <PageHeader eyebrow="HR" title={mode === "edit" ? "Edit employee" : "New employee"} description="System accounts should keep their mapped role so automatic postings resolve correctly." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/hr/employees">Back to employees</Link>} />
    {msg && <p role="status" className="mb-3 text-sm text-destructive">{msg}</p>}
    <EmployeeForm key={initial?.id ?? "new"} initial={initial} departments={departments.data?.items ?? []} pending={save.isPending} onSubmit={(payload) => { setMsg("); save.mutate(payload); }} />
  </>;
}

function EmployeeForm({ initial, departments, pending, onSubmit }: { initial?: Row; departments: Row[]; pending: boolean; onSubmit: (payload: Row) => void }) {
  const [form, setForm] = useState({
    branch_id: "",
    employee_number: "",
    user_id: "",
    first_name: "",
    last_name: "",
    email: "",
    phone: "",
    address: "",
    emergency_contact: "",
    department_id: "",
    designation: "",
    job_title: "",
    manager_id: "",
    employment_type: "full_time",
    joining_date: "",
    documents: [],
    status: "active",
  });
  const set = (key: keyof typeof form, value: string | boolean) => setForm((current) => ({ ...current, [key]: value }));
  const submit = (event: Event) => {
    event.preventDefault();
    onSubmit({
      branch_id: form.branch_id,
      employee_number: form.employee_number || null,
      user_id: form.user_id || null,
      first_name: form.first_name,
      last_name: form.last_name,
      email: form.email || null,
      phone: form.phone || null,
      address: form.address || null,
      emergency_contact: typeof form.emergency_contact === "object" ? form.emergency_contact : {},
      department_id: form.department_id || null,
      designation: form.designation || null,
      job_title: form.job_title || null,
      manager_id: form.manager_id || null,
      employment_type: form.employment_type,
      joining_date: form.joining_date || null,
      documents: typeof form.documents === "object" ? form.documents : [],
      status: form.status,
    });
  };
  return <Panel className="max-w-3xl p-5">
    <form className="grid gap-4 sm:grid-cols-2" onSubmit={submit}>
      <Field label="Branch" value={form.branch_id} onChange={(value) => set("branch_id", value)} required />
      <Field label="Employee number" value={form.employee_number} onChange={(value) => set("employee_number", value)} required />
      <Field label="First name" value={form.first_name} onChange={(value) => set("first_name", value)} required />
      <Field label="Last name" value={form.last_name} onChange={(value) => set("last_name", value)} required />
      <Field label="Email" value={form.email} onChange={(value) => set("email", value)} />
      <Field label="Phone" value={form.phone} onChange={(value) => set("phone", value)} />
      <Field label="Address" value={form.address} onChange={(value) => set("address", value)} />
      <Field label="Emergency contact" value={JSON.stringify(form.emergency_contact)} onChange={(value) => set("emergency_contact", JSON.parse(value))} />
      <Field label="Department" value={form.department_id} onChange={(value) => set("department_id", value)} options={[["", "No department"], ...departments.map((row) => [row.id, `${row.code} · ${row.name}`] as [string, string])]} />
      <Field label="Designation" value={form.designation} onChange={(value) => set("designation", value)} />
      <Field label="Job title" value={form.job_title} onChange={(value) => set("job_title", value)} />
      <Field label="Manager" value={form.manager_id} onChange={(value) => set("manager_id", value)} options={[["", "None"], ...departments.filter((row) => row.id !== initial?.id).map((row) => [row.id, `${row.code} · ${row.name}`] as [string, string])]} />
      <Field label="Employment type" value={form.employment_type} onChange={(value) => set("employment_type", value)} options={["full_time", "part_time", "contract", "intern"]} />
      <Field label="Joining date" type="date" value={form.joining_date} onChange={(value) => set("joining_date", value)} />
      <Field label="Status" value={form.status} onChange={(value) => set("status", value)} options={["active", "suspended", "resigned", "terminated"]} />
      <Field label="Documents" value={form.documents} onChange={(value) => set("documents", value)} />
      <div className="sm:col-span-2"><Field label="Description" value={form.description || ""} onChange={(value) => set("description", value)} /></div>
      <div className="sm:col-span-2"><Button disabled={pending}>{pending ? "Saving…" : "Save employee"}</Button></div>
    </form>
  </>;
}

function AttendancePage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const canManage = Boolean(organizationId && hasPermission("hr.attendance.manage", organizationId));
  const attendance = useQuery({
    queryKey: ["hr", "attendance", org, statusFilter],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/attendance?${qs(org, { status: statusFilter || null, limit: "200" })}`),
  });
  const rows: Row[] = useMemo(() => (attendance.data?.items ?? []).filter((row: Row) =>
    (!search || `${row.employee_number ?? ""} ${row.first_name ?? ""} ${row.last_name ?? ""}`.toLowerCase().includes(search.toLowerCase())) && (!statusFilter || row.status === statusFilter), [attendance.data, search, statusFilter]);
  return <>
    <PageHeader eyebrow="HR" title="Attendance" description="Check-in, check-out and working hours records." actions={<Link className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground" to="/app/hr/employees">Back to employees</Link>} />
    <Panel className="overflow-hidden">
      <div className="flex flex-wrap items-end gap-3 border-b p-4"><Field label="From" type="date" value={""} onChange={(value) => {/* filter */}} /><Field label="To" type="date" value={""} onChange={(value) => {/* filter */}} /><select aria-label="Filter status" className="h-9 rounded-md border bg-background px-2" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">All statuses</option>{["present", "absent", "leave", "holiday"].map((value) => <option key={value} value={value}>{value}</option>)}</select><span className="text-muted-foreground">{attendance.data?.total ?? rows.length} entries</span></div>
      </div>
      {attendance.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No attendance records" description="Record check-in and check-out to populate attendance." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Employee", "Date", "Check-in", "Check-out", "Working hours", "Overtime", "Status", ""].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 capitalize">{row.first_name} {row.last_name}</td><td className="px-4 py-3">{row.work_date}</td><td className="px-4 py-3">{row.check_in ?? "—"}</td><td className="px-4 py-3">{row.check_out ?? "—"}</td><td className="px-4 py-3">{row.working_hours ?? "0.00"}</td><td className="px-4 py-3">{row.overtime_hours ?? "0.00"}</td><td className="px-4 py-3 capitalize">{row.status}</td><td className="px-4 py-3 text-right">{canManage && <span className="inline-flex gap-3"><Link className="text-primary hover:underline" to={`/app/hr/employees/${row.employee_id}/edit`}>Edit</Link>}</span>}</td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function LeaveFormPage({ mode }: { mode: "create" | "edit" }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const params = useParams();
  const navigate = useNavigate();
  const id = params.id;
  const detail = useQuery({
    queryKey: ["hr", "leave", org, id],
    enabled: mode === "edit" && Boolean(org) && Boolean(id),
    queryFn: () => request<Row>(`/hr/leave-requests/${id}?${qs(org)}`),
  });
  const leaveTypes = useQuery({
    queryKey: ["hr", "leave-types", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/leave-types?${qs(org)}`),
  });
  const [msg, setMsg] = useState("");
  const save = useMutation({
    mutationFn: (payload: Row) => request<Row>(`/hr/leave-requests${mode === "edit" ? `/${id}` : ""}?${qs(org)}`, { method: mode === "edit" ? "PUT" : "POST", body: JSON.stringify(payload) }),
    onSuccess: async (row) => { await qc.invalidateQueries({ queryKey: ["hr"] }); navigate(`/app/hr/leave/${row.id}`); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  if (mode === "edit" && detail.isLoading) return <div className="p-8 text-sm text-muted-foreground">Loading leave request…</div>;
  if (mode === "edit" && detail.isError) return <div role="alert" className="p-8 text-sm text-destructive">Could not load leave request.</div>;
  const initial = mode === "edit" ? detail.data : undefined;
  return <>
    <PageHeader eyebrow="HR" title={mode === "edit" ? "Edit leave request" : "New leave request"} description="Submit a leave application for approval." actions={<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/hr/leave">Back to leave management</Link>} />
    {msg && <p role="status" className="mb-3 text-sm text-destructive">{msg}</p>}
    <Panel className="p-5">
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); save.mutate({}); }}>
        <Field label="Leave type" value={initial?.leave_type_id ?? ""} onChange={(value) => set("leave_type_id", value)} options={leaveTypes.data?.items?.map((row: Row) => [row.id, `${row.code} · ${row.name}`] as [string, string])} required />
        <Field label="Start date" type="date" value={initial?.start_date ?? ""} onChange={(value) => set("start_date", value)} required />
        <Field label="End date" type="date" value={initial?.end_date ?? ""} onChange={(value) => set("end_date", value)} required />
        <Field label="Days" value={initial?.days ?? "1"} type="number" min="1" onChange={(value) => set("days", value)} required />
        <Field label="Reason" value={initial?.reason ?? ""} onChange={(value) => set("reason", value)} />
        <div className="sm:col-span-2"><Button disabled={pending}>{pending ? "Saving…" : "Submit request"}</Button></div>
      </form>
    </Panel>
  </>;
}

function LeaveDetailPage() {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const params = useParams();
  const qc = useQueryClient();
  const id = params.id;
  const [msg, setMsg] = useState("");
  const detail = useQuery({
    queryKey: ["hr", "leave", org, id],
    enabled: Boolean(org) && Boolean(id),
    queryFn: () => request<Row>(`/hr/leave-requests/${id}?${qs(org)}`),
  });
  const act = useMutation({
    mutationFn: (action: "approve" | "reject") => request<Row>(`/hr/leave-requests/${id}/review?${qs(org)}`, { method: "POST" }),
    onSuccess: async () => { setMsg("Leave request updated."); await qc.invalidateQueries({ queryKey: ["hr"] }); await detail.refetch(); },
    onError: (error) => setMsg(error instanceof Error ? error.message : "Request failed."),
  });
  if (detail.isLoading) return <div className="p-8 text-sm text-muted-foreground">Loading leave request…</div>;
  if (detail.isError) return <div role="alert" className="p-8 text-sm text-destructive">Could not load leave request.</div>;
  const leave: Row = detail.data?.leave ?? {};
  const canApprove = Boolean(organizationId && hasPermission("hr.leave.approve", organizationId));
  return <>
    <PageHeader eyebrow="HR" title={`Leave request ${leave.number ?? id}`} description="Submit and track leave applications." actions={canApprove ? <Button variant="outline" onClick={() => void act.mutate("approve")} disabled={act.isPending}>Approve</Button> : ""}<Button variant="outline" onClick={() => void act.mutate("reject")} disabled={act.isPending}>Reject</Button>}<Link className="inline-flex h-9 items-center rounded-md border px-4 text-sm" to="/app/hr/leave">Back</Link> />
    {msg && <p role="status" className="mb-3 text-sm text-muted-foreground">{msg}</p>}
    <Panel title="Leave request details" description="View and manage leave request status." className="mb-5 p-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Meta label="Status"><StatusBadge value={leave.status ?? "pending"} /></Meta>
        <Meta label="Employee">{leave.first_name ?? "—"} {leave.last_name ?? "—"}</Meta>
        <Meta label="Leave type">{leave.leave_type_code ?? "—"}</Meta>
        <Meta label="Start date">{leave.start_date ?? "—"}</Meta>
        <Meta label="End date">{leave.end_date ?? "—"}</Meta>
        <Meta label="Days">{leave.days ?? "—"}</Meta>
        <Meta label="Reason">{leave.reason ?? "—"}</Meta>
        {leave.reviewed_at && <Meta label="Reviewed at">{String(leave.reviewed_at).slice(0, 19).replace("T", " ")}</Meta>}
      </div>
    </Panel>
  </>;
}

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">{label}</p><div className="mt-1 text-sm">{children}</div></div>;
}

function PayslipsPage() {
  const { request } = useAuth();
  const { organizationId, branchId } = useWorkspace();
  const org = organizationId ?? "";
  const [range, setRange] = useState({ from: monthStart(), to: today() });
  const [employeeFilter, setEmployeeFilter] = useState("");
  const canManage = Boolean(organizationId && hasPermission("payroll.manage", organizationId));
  const payslips = useQuery({
    queryKey: ["hr", "payslips", org, range],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/payroll-runs?${qs(org, { branch_id: branchId, date_from: range.from || null, date_to: range.to || null })}`),
  });
  const rows: Row[] = payslips.data?.items ?? [];
  return <>
    <PageHeader eyebrow="HR" title="Payslips" description="Generated payslips from finalized payroll runs." actions={canManage ? <Button variant="outline" onClick={() => void download(`/hr/payroll-runs?${qs(org, { branch_id: branchId, format: "csv" })}`, "payroll-history.csv")} disabled={!org || !canManage}><Download className="mr-2 size-4" />CSV</Button> : undefined} />
    <Panel className="mb-5 p-4"><div className="flex flex-wrap items-end gap-3"><Field label="From" type="date" value={range.from} onChange={(value) => setRange((current) => ({ ...current, from: value }))} /><Field label="To" type="date" value={range.to} onChange={(value) => setRange((current) => ({ ...current, to: value }))} /><SelectField label="Employee" value={employeeFilter} onChange={(value) => setEmployeeFilter(value)} options={[["", "All employees"], ...(payslips.data?.items ?? []).map((row: Row) => [row.employee_id, `${row.employee_number} · ${row.first_name} ${row.last_name}`] as [string, string])]} /></div></Panel>
    {payslips.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No payslips" description="Run payroll to generate payslips." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Employee", "Period", "Basic", "Allowances", "Deductions", "Net", ""].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 capitalize">{row.first_name} {row.last_name}</td><td className="px-4 py-3">{row.period_start} to {row.period_end}</td><td className="px-4 py-3">{money(row.basic)}</td><td className="px-4 py-3">{money(row.allowances)}</td><td className="px-4 py-3">{money(row.deductions)}</td><td className="px-4 py-3">{money(row.net)}</td><td className="px-4 py-3 text-right">{canManage && <span className="inline-flex gap-3"><Link className="text-primary hover:underline" to={`/app/hr/payroll/${row.id}`}>View</Link>}</span>}</td></tr>)}</tbody></table></div>}
  </>;
}

function LoansPage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const [search, setSearch] = useState("");
  const canManage = Boolean(organizationId && hasPermission("hr.loans.manage", organizationId));
  const loans = useQuery({
    queryKey: ["hr", "loans", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/loans?${qs(org, { limit: "200" })}`),
  });
  const rows: Row[] = useMemo(() => (loans.data?.items ?? []).filter((row: Row) =>
    (!search || `${row.employee_number ?? ""} ${row.first_name ?? ""} ${row.last_name ?? ""}`.toLowerCase().includes(search.toLowerCase()))), [loans.data, search]);
  return <>
    <PageHeader eyebrow="HR" title="Employee loans" description="Salary advances and loan repayments." actions={canManage ? <Button variant="outline" onClick={() => void download(`/hr/loans?${qs(org, { format: "csv" })}`, "loans-history.csv")} disabled={!org || !canManage}><Download className="mr-2 size-4" />CSV</Button> : undefined} />
    <Panel className="overflow-hidden">
      <div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" /><input aria-label="Search loans" className="h-10 w-full rounded-md border bg-background pl-9 pr-3 text-sm" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by employee name or number…" /></div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground"><span>{loans.data?.total ?? rows.length} loans</span></div>
      </div>
      {loans.isLoading ? <div className="p-8 text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <EmptyState title="No employee loans" description="Request salary advances or view loan history." /> : <div className="overflow-x-auto"><table className="w-full min-w-[820px] text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{["Employee", "Principal", "Outstanding", "Status", "Actions"].map((header) => <th key={header} className="px-4 py-3 font-semibold">{header}</th>)}</tr></thead><tbody className="divide-y">{rows.map((row) => <tr key={row.id} className="hover:bg-muted/20"><td className="px-4 py-3 capitalize">{row.first_name} {row.last_name}</td><td className="px-4 py-3">{money(row.principal)}</td><td className="px-4 py-3">{money(row.outstanding)}</td><td className="px-4 py-3 capitalize">{row.status}</td><td className="px-4 py-3 text-right">{canManage && <span className="inline-flex gap-2"><Button size="sm" variant="outline" onClick={() => window.open(`/hr/loans/${row.id}/approve?decision=approved`, "_self")} disabled={row.status !== "pending"}><CheckCircle className="mr-1 size-3" /> Approve</Button><Button size="sm" variant="outline" onClick={() => window.open(`/hr/loans/${row.id}/approve?decision=rejected`, "_self")} disabled={row.status !== "pending"}><XCircle className="mr-1 size-3" /> Reject</Button></span>}</td></tr>)}</tbody></table></div>}
    </Panel>
  </>;
}

function SelfServicePage() {
  const { request, hasPermission } = useAuth();
  const { organizationId } = useWorkspace();
  const org = organizationId ?? "";
  const qc = useQueryClient();
  const employee = useQuery({
    queryKey: ["hr", "self", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/self?${qs(org)}`),
  });
  const leaveRequests = useQuery({
    queryKey: ["hr", "self-leave", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/leave-requests?${qs(org)}`),
  });
  const payslips = useQuery({
    queryKey: ["hr", "self-payslips", org],
    enabled: Boolean(org),
    queryFn: () => request<Row>(`/hr/payroll-runs?${qs(org, { status: "finalized" })}`),
  });
  const employeeDetail: Row = employee.data ?? {};
  return <>
    <PageHeader eyebrow="HR" title="My profile" description="View your profile, payslips and leave balances.">
      {hasPermission("hr.self_service", organizationId) && <Button variant="outline" onClick={() => qc.invalidateQueries({ queryKey: ["hr"] })}>...</Button>}
    </PageHeader>
    <Panel className="p-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Panel title="Profile" description="Employee information">
          {employeeDetail.employee_number && <p><strong>Employee ID:</strong> {employeeDetail.employee_number}</p>}
          {employeeDetail.first_name && <p><strong>Name:</strong> {employeeDetail.first_name} {employeeDetail.last_name}</p>}
          {employeeDetail.email && <p><strong>Email:</strong> {employeeDetail.email}</p>}
          {employeeDetail.phone && <p><strong>Phone:</strong> {employeeDetail.phone}</p>}
          {employeeDetail.department_name && <p><strong>Department:</strong> {employeeDetail.department_name}</p>}
          {employeeDetail.designation && <p><strong>Designation:</strong> {employeeDetail.designation}</p>}
          {employeeDetail.joining_date && <p><strong>Joining date:</strong> {employeeDetail.joining_date}</p>}
          {employeeDetail.status && <p><strong>Status:</strong> <StatusBadge value={employeeDetail.status} /></p>}
        </Panel>
        <Panel title="Leave requests" description="Your leave applications">
          {leaveRequests.data?.items?.length > 0 ? <ul className="list-disc pl-5">{leaveRequests.data?.items?.map((lr: Row) => <li key={lr.id}><span className="font-medium">{lr.leave_type_code ?? "Leave"}</span>: {lr.start_date} to {lr.end_date} ({lr.days} days) - {lr.status}</li>)}</ul> : <p className="text-sm text-muted-foreground">No leave requests found.</p>}
        </Panel>
        <Panel title="Payslips" description="Your generated payslips">
          {payslips.data?.items?.length > 0 ? <ul className="list-disc pl-5">{payslips.data?.items?.map((pr: Row) => <li key={pr.id}><span className="font-medium">Period</span>: {pr.period_start} to {pr.period_end} - Net: {money(pr.net)}</li>)}</ul> : <p className="text-sm text-muted-foreground">No finalized payslips yet.</p>}
        </Panel>
      </div>
    </Panel>
  </>;
}