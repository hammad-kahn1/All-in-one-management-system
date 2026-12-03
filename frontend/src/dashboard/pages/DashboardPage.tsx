import { useQuery } from "@tanstack/react-query";
import { Activity, Boxes, Building2, BriefcaseBusiness, CircleDollarSign, Package, Plus, ShoppingCart, Users, WalletCards } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";
import { EmptyState, PageHeader, Panel } from "@/dashboard/components/AdminUI";
import type { DashboardMetric, DashboardOverview } from "@/services/adminApi";

const metricCards = [
  { key: "revenue", icon: CircleDollarSign, color: "text-emerald-600 bg-emerald-500/10" },
  { key: "expenses", icon: WalletCards, color: "text-rose-600 bg-rose-500/10" },
  { key: "net_profit", icon: Activity, color: "text-blue-600 bg-blue-500/10" },
  { key: "customers", icon: Users, color: "text-violet-600 bg-violet-500/10" },
  { key: "employees", icon: BriefcaseBusiness, color: "text-amber-600 bg-amber-500/10" },
  { key: "products", icon: Package, color: "text-cyan-600 bg-cyan-500/10" },
];

function MetricCard({ metric, icon: Icon, color }: { metric: DashboardMetric; icon: typeof Users; color: string }) {
  return <article className="rounded-xl border bg-card p-4 shadow-sm sm:p-5">
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0"><p className="truncate text-xs font-medium text-muted-foreground">{metric.label}</p>
        <p className="mt-3 text-2xl font-semibold tracking-tight">{metric.available ? metric.value?.toLocaleString() ?? "—" : <span className="text-base text-muted-foreground">Unavailable</span>}</p>
      </div>
      <span className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${color}`}><Icon className="size-[18px]" /></span>
    </div>
    <p className="mt-3 min-h-8 text-[10px] leading-4 text-muted-foreground">{metric.available ? "Current organization record count." : metric.reason}</p>
  </article>;
}

export function DashboardPage() {
  const navigate = useNavigate();
  const { request, hasPermission } = useAuth();
  const { organizationId, organizationName, branchId } = useWorkspace();
  const overview = useQuery({
    queryKey: ["dashboard", organizationId, branchId, "overview"],
    queryFn: () => request<DashboardOverview>(`/organizations/${organizationId}/dashboard/overview${branchId ? `?branch_id=${branchId}` : ""}`),
    enabled: Boolean(organizationId),
    staleTime: 30_000,
  });

  if (overview.isLoading) return <div className="space-y-6"><div className="h-8 w-60 animate-pulse rounded bg-muted" /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{Array.from({ length: 6 }, (_, i) => <div key={i} className="h-36 animate-pulse rounded-xl border bg-card" />)}</div></div>;
  if (overview.error || !overview.data) return <div className="rounded-xl border border-destructive/20 bg-destructive/5 p-6 text-sm text-destructive">Dashboard data could not be loaded. Please try again.</div>;

  const data = overview.data;
  const secondaryMetrics = [data.metrics.members, data.metrics.branches].filter((item): item is DashboardMetric => Boolean(item));
  const canInvite = hasPermission("users.create", organizationId ?? undefined);

  return <div className="space-y-7">
    <PageHeader
      eyebrow="Business overview"
      title={`Welcome to ${organizationName}`}
      description="A live view of your organization setup and the activity available in BizFlow."
      actions={canInvite ? <Button onClick={() => navigate("/app/users?invite=1")}><Plus className="size-4" />Invite member</Button> : undefined}
    />

    <section aria-label="Key business metrics" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
      {metricCards.map(({ key, icon, color }) => <MetricCard key={key} metric={data.metrics[key] ?? { label: key, available: false, value: null, reason: "This metric is not available." }} icon={icon} color={color} />)}
    </section>

    <section className="grid gap-3 sm:grid-cols-2">
      {secondaryMetrics.map((metric, index) => <div key={metric.label} className="flex items-center gap-4 rounded-xl border bg-card px-5 py-4 shadow-sm">
        <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">{index === 0 ? <Users className="size-5" /> : <Building2 className="size-5" />}</span>
        <div><p className="text-xs text-muted-foreground">{metric.label}</p><p className="mt-0.5 text-xl font-semibold">{metric.value?.toLocaleString() ?? "—"}</p></div>
      </div>)}
    </section>

    <section className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
      <Panel title="Business performance" description="Revenue and sales trends will appear when those modules are connected.">
        {data.monthly_performance?.length ? <div className="h-[280px] p-4" role="img" aria-label="Monthly revenue and expenses chart">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.monthly_performance} margin={{ top: 10, right: 8, left: -18, bottom: 0 }}>
              <defs><linearGradient id="revenueFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#2563eb" stopOpacity={0.22} /><stop offset="95%" stopColor="#2563eb" stopOpacity={0} /></linearGradient></defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
              <XAxis dataKey="period" tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: "var(--muted-foreground)" }} />
              <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: "var(--muted-foreground)" }} />
              <Tooltip />
              <Area type="monotone" dataKey="revenue" stroke="#2563eb" fill="url(#revenueFill)" strokeWidth={2} />
              <Area type="monotone" dataKey="expenses" stroke="#f97316" fill="transparent" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div> : <EmptyState title="No financial series available" description="Revenue, expenses, and profit are not estimated from incomplete data. The finance modules are not connected yet." icon={<ShoppingCart className="size-5" />} />}
      </Panel>
      <Panel title="Recent activity" description="Administrative actions recorded for this organization." action={<Link className="text-xs font-medium text-primary hover:underline" to="/app/audit">View audit log</Link>}>
        {data.recent_activity.length ? <ul className="divide-y">
          {data.recent_activity.map((item) => <li key={item.id} className="flex items-start gap-3 px-5 py-3.5">
            <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"><Activity className="size-4" /></span>
            <div className="min-w-0 flex-1"><p className="text-xs font-medium">{item.action.replaceAll(".", " ")}</p><p className="mt-1 truncate text-[10px] text-muted-foreground">{item.user_name ?? "System"} · {item.entity_type}</p></div>
            <time className="shrink-0 text-[10px] text-muted-foreground" dateTime={item.created_at}>{new Date(item.created_at).toLocaleDateString()}</time>
          </li>)}
        </ul> : <EmptyState title="Nothing to show yet" description="New organization administration actions will appear here." />}
      </Panel>
    </section>

    <section className="grid gap-4 lg:grid-cols-3">
      <Panel title="Recent transactions" description="Sales and purchase records"><EmptyState title="Transactions unavailable" description="Sales and purchase modules are not connected yet." icon={<WalletCards className="size-5" />} /></Panel>
      <Panel title="Inventory alerts" description="Stock monitoring"><EmptyState title="No inventory data" description="Low-stock alerts will appear when inventory is configured." icon={<Boxes className="size-5" />} /></Panel>
      <Panel title="Upcoming tasks" description="Your team's next steps"><EmptyState title="No tasks available" description="Task and workflow modules are not connected yet." icon={<Activity className="size-5" />} /></Panel>
    </section>
  </div>;
}
