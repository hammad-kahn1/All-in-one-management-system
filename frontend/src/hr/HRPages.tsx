import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";

type Row = Record<string, unknown>;
const sections = [
  ["dashboard", "HR dashboard"], ["employees", "Employees"], ["departments", "Departments"],
  ["attendance", "Attendance"], ["leave", "Leave management"], ["payroll", "Payroll"], ["loans", "Advances and loans"], ["self-service", "My profile"],
] as const;

export function HRPage({ page = "dashboard" }: { page?: string }) {
  const { request } = useAuth();
  const { organizationId } = useWorkspace();
  const [search, setSearch] = useState("");
  const section = sections.find(([key]) => key === page) ?? sections[0];
  const endpoint = page === "employees" ? "employees" : page === "departments" ? "departments" : page === "attendance" ? "attendance" : page === "leave" ? "leave-requests" : page === "payroll" ? "payroll-runs" : page === "loans" ? "loans" : null;
  const query = useQuery({
    queryKey: ["hr", organizationId, endpoint, search],
    queryFn: () => request<{ items?: Row[]; total?: number; employee?: Row; attendance?: Row[]; leave_requests?: Row[]; payslips?: Row[] }>(`/hr/${endpoint ?? "self"}?organization_id=${organizationId}${endpoint === "employees" && search ? `&search=${encodeURIComponent(search)}` : ""}`),
    enabled: Boolean(organizationId),
  });
  const rows = useMemo(() => endpoint ? query.data?.items ?? [] : [], [endpoint, query.data]);
  const title = section[1];
  return <main className="mx-auto w-full max-w-7xl space-y-6 p-4 md:p-8">
    <header><p className="text-sm text-muted-foreground">People operations</p><h1 className="mt-1 text-2xl font-semibold">{title}</h1><p className="mt-2 text-sm text-muted-foreground">Employee records, attendance, leave, and payroll for this organization.</p></header>
    <nav aria-label="HR pages" className="flex flex-wrap gap-2">{sections.map(([key, label]) => <Link key={key} to={`/app/hr${key === "dashboard" ? "" : `/${key}`}`} className={`rounded-lg border px-3 py-2 text-sm ${key === page ? "bg-primary text-primary-foreground" : "hover:bg-muted"}`}>{label}</Link>)}</nav>
    {page === "employees" && <label className="block max-w-sm"><span className="mb-1 block text-sm font-medium">Search employees</span><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name, email, or employee number" className="w-full rounded-lg border bg-background px-3 py-2" /></label>}
    {query.isLoading && <p role="status" className="rounded-xl border p-6 text-sm text-muted-foreground">Loading {title.toLowerCase()}…</p>}
    {query.isError && <p role="alert" className="rounded-xl border border-destructive/40 p-6 text-sm">Could not load this HR information. Check your access and try again.</p>}
    {query.isSuccess && <section className="overflow-x-auto rounded-xl border bg-card">
      {endpoint ? rows.length ? <table className="w-full min-w-[600px] text-left text-sm"><thead className="border-b bg-muted/50"><tr>{Object.keys(rows[0]).filter((key) => !["documents", "emergency_contact", "details", "repayments", "allowances", "deductions"].includes(key)).slice(0, 7).map((key) => <th key={key} className="px-4 py-3 font-medium capitalize">{key.replaceAll("_", " ")}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={String(row.id ?? index)} className="border-b last:border-0">{Object.entries(row).filter(([key]) => !["documents", "emergency_contact", "details", "repayments", "allowances", "deductions"].includes(key)).slice(0, 7).map(([key, value]) => <td key={key} className="px-4 py-3">{value == null ? "—" : String(value)}</td>)}</tr>)}</tbody></table> : <p className="p-6 text-sm text-muted-foreground">No {title.toLowerCase()} records yet.</p>
        : <div className="grid gap-4 p-5 md:grid-cols-3"><Summary label="Attendance entries" value={query.data?.attendance?.length ?? 0} /><Summary label="Leave requests" value={query.data?.leave_requests?.length ?? 0} /><Summary label="Finalized payslips" value={query.data?.payslips?.length ?? 0} /><p className="text-sm text-muted-foreground md:col-span-3">Your profile and payroll details are visible only to your linked employee account.</p></div>}
    </section>}
    {page === "dashboard" && <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">{sections.slice(1).map(([key, label]) => <Link key={key} to={`/app/hr/${key}`} className="rounded-xl border bg-card p-5 transition hover:bg-muted/50"><h2 className="font-medium">{label}</h2><p className="mt-2 text-sm text-muted-foreground">Open {label.toLowerCase()} workspace</p></Link>)}</section>}
    {page === "payroll" && <p className="text-xs text-muted-foreground">Payroll creation, approval, and finalization are available through the protected HR API. Configure payroll accounting accounts before finalizing.</p>}
  </main>;
}

function Summary({ label, value }: { label: string; value: number }) {
  return <div className="rounded-lg border p-4"><p className="text-sm text-muted-foreground">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>;
}
