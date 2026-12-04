import { useEffect, useMemo, useState } from "react";
import type { FormEvent, PropsWithChildren } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, BarChart3, Bell, Boxes, BriefcaseBusiness, Building2, CalendarDays, ChevronDown,
  ChevronsLeft, ChevronsRight, CircleDollarSign, CreditCard, Landmark, LayoutDashboard,
  Scale,
  Menu, Moon, Package, Search, Settings, ShieldCheck, ShoppingCart, Sun,
  Truck, Users, WalletCards, X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/auth/AuthContext";
import { useWorkspace } from "@/dashboard/WorkspaceContext";

const sidebarPreference = "bizflow.sidebar-collapsed";
const themePreference = "bizflow.theme";

function readBoolean(key: string, fallback: boolean): boolean {
  try {
    const value = window.localStorage.getItem(key);
    return value === null ? fallback : value === "true";
  } catch { return fallback; }
}

function readTheme(): "light" | "dark" {
  try { return window.localStorage.getItem(themePreference) === "dark" ? "dark" : "light"; }
  catch { return "light"; }
}

const businessLinks = [
  { label: "Customers", icon: Users },
  { label: "Suppliers", icon: Truck },
  { label: "Products", icon: Package },
  { label: "Inventory", icon: Boxes },
  { label: "Sales", icon: ShoppingCart },
  { label: "Purchases", icon: BriefcaseBusiness },
];
const financeLinks = [
  { label: "Accounting", icon: WalletCards, to: "/app/accounting", permission: "accounting.read" },
  { label: "HR & Payroll", icon: Users, to: "/app/hr", permission: "employees.read" },
  { label: "Receivables", icon: CircleDollarSign, to: "/app/accounting/receivables", permission: "accounting.receivables.manage" },
  { label: "Payables", icon: CreditCard, to: "/app/accounting/payables", permission: "accounting.payables.manage" },
  { label: "Cash & bank", icon: Landmark, to: "/app/accounting/cash-bank", permission: "accounting.bank.manage" },
  { label: "Tax", icon: Scale, to: "/app/accounting/tax", permission: "accounting.tax.manage" },
  { label: "Periods", icon: CalendarDays, to: "/app/accounting/periods", permission: "accounting.periods.manage" },
  { label: "Reports", icon: BarChart3, to: "/app/accounting/reports", permission: "accounting.read" },
];

function NavGroup({ title, children, collapsed }: PropsWithChildren<{ title: string; collapsed: boolean }>) {
  return <div className="mt-6">
    {!collapsed && <p className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-sidebar-foreground/50">{title}</p>}
    <div className="space-y-1">{children}</div>
  </div>;
}

function SideLink({ to, label, icon: Icon, collapsed, onNavigate }: { to: string; label: string; icon: typeof LayoutDashboard; collapsed: boolean; onNavigate?: () => void }) {
  return <NavLink
    to={to}
    onClick={onNavigate}
    title={collapsed ? label : undefined}
    className={({ isActive }) => `flex h-10 items-center gap-3 rounded-lg px-3 text-sm transition-colors ${isActive ? "bg-sidebar-primary text-sidebar-primary-foreground shadow-sm" : "text-sidebar-foreground/75 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"} ${collapsed ? "justify-center px-0" : ""}`}
  >
    <Icon className="size-[17px] shrink-0" aria-hidden="true" />
    {!collapsed && <span>{label}</span>}
  </NavLink>;
}

export function DashboardLayout() {
  const { user, logout, hasPermission } = useAuth();
  const { organizationId, organizationName, branches, branchId, branchName, setOrganizationId, setBranchId } = useWorkspace();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => readBoolean(sidebarPreference, false));
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">(readTheme);
  const [search, setSearch] = useState("");
  const organizations = user?.organizations.filter((item) => item.membership_status === "active") ?? [];

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    try { window.localStorage.setItem(themePreference, theme); } catch { /* Theme remains active for this page view. */ }
  }, [theme]);

  useEffect(() => {
    try { window.localStorage.setItem(sidebarPreference, String(collapsed)); } catch { /* Collapse state is optional. */ }
  }, [collapsed]);

  const breadcrumb = useMemo(() => {
    const pageNames: Record<string, string> = {
      app: "Dashboard", users: "Users", roles: "Roles & permissions", customers: "Customers", suppliers: "Suppliers", products: "Products", inventory: "Inventory", warehouses: "Warehouses", sales: "Sales", quotations: "Quotations", orders: "Sales orders", invoices: "Invoices", payments: "Payments", returns: "Sales returns",
      audit: "Audit logs", organization: "Organization", branches: "Branches",
      accounting: "Accounting", journals: "Journals", categories: "Categories",
      hr: "HR & Payroll", employees: "Employees", departments: "Departments", attendance: "Attendance", leave: "Leave management", payroll: "Payroll", loans: "Advances and loans", "self-service": "My profile",
      "trial-balance": "Trial balance", ledger: "Ledger", "profit-loss": "Profit & loss", "balance-sheet": "Balance sheet",
      receivables: "Receivables", payables: "Payables", "cash-bank": "Cash & bank", reconciliation: "Bank reconciliation",
      tax: "Tax management", periods: "Financial periods", "cash-flow": "Cash flow", "journal-report": "Journal report",
      "tax-summary": "Tax summary",
    };
    return location.pathname.split("/").filter(Boolean).slice(1).map((item) => pageNames[item] ?? item);
  }, [location.pathname]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!search.trim() || !organizationId || !hasPermission("users.read", organizationId)) return;
    navigate(`/app/users?search=${encodeURIComponent(search.trim())}`);
    setSearch("");
  }

  const showUsers = Boolean(organizationId && hasPermission("users.read", organizationId, branchId));
  const showSettings = Boolean(organizationId && hasPermission("settings.manage", organizationId));
  const sidebarWidth = collapsed ? "md:w-[76px]" : "md:w-[264px]";
  const closeMobileNavigation = () => setMobileOpen(false);
  const toggleNavigation = () => {
    if (window.matchMedia("(min-width: 768px)").matches) setCollapsed((value) => !value);
    else setMobileOpen((value) => !value);
  };

  return <div className="flex h-svh min-h-[620px] overflow-hidden bg-background text-foreground">
    {mobileOpen && <button aria-label="Close navigation" className="fixed inset-0 z-30 bg-black/35 md:hidden" onClick={() => setMobileOpen(false)} />}
    <aside className={`fixed inset-y-0 left-0 z-40 flex w-[264px] flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-all duration-200 ${sidebarWidth} ${mobileOpen ? "translate-x-0" : "-translate-x-full md:translate-x-0"}`}>
      <div className={`flex h-[68px] items-center border-b border-sidebar-border px-4 ${collapsed ? "md:justify-center md:px-2" : "justify-between"}`}>
        <Link to="/app" className="flex min-w-0 items-center gap-3" aria-label="BizFlow ERP home">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm"><Building2 className="size-5" /></span>
          {!collapsed && <span className="truncate text-sm font-semibold tracking-tight">BizFlow <span className="font-normal text-sidebar-foreground/55">ERP</span></span>}
        </Link>
        <Button variant="ghost" size="icon" className="size-8 md:hidden" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X className="size-4" /></Button>
      </div>

      <div className={`border-b border-sidebar-border px-3 py-4 ${collapsed ? "md:px-2" : ""}`}>
        {!collapsed && <label htmlFor="organization-picker" className="mb-1.5 block px-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-sidebar-foreground/45">Workspace</label>}
        <div className="relative">
          <Building2 className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-sidebar-foreground/50" />
          <select id="organization-picker" aria-label="Select organization" className={`h-10 w-full appearance-none rounded-lg border border-sidebar-border bg-sidebar-accent/70 pl-9 pr-7 text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring ${collapsed ? "md:px-2 md:text-transparent" : ""}`} value={organizationId ?? ""} onChange={(event) => setOrganizationId(event.target.value)}>
            {organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}
            {organizations.length === 0 && <option value="">No active organization</option>}
          </select>
          {!collapsed && <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-sidebar-foreground/50" />}
        </div>
        {!collapsed && <div className="relative mt-2">
          <select aria-label="Select branch" className="h-9 w-full appearance-none rounded-lg border border-sidebar-border bg-sidebar px-3 pr-8 text-xs text-sidebar-foreground/70 outline-none focus-visible:ring-2 focus-visible:ring-ring" value={branchId ?? ""} onChange={(event) => setBranchId(event.target.value || null)}>
            <option value="">All branches</option>
            {branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.name} · {branch.code}</option>)}
          </select>
          <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-sidebar-foreground/45" />
        </div>}
      </div>

      <nav aria-label="Main navigation" className={`min-h-0 flex-1 overflow-y-auto px-3 pb-5 ${collapsed ? "md:px-2" : ""}`}>
        <NavGroup title="Workspace" collapsed={collapsed}>
          <SideLink to="/app" label="Dashboard" icon={LayoutDashboard} collapsed={collapsed} onNavigate={closeMobileNavigation} />
        </NavGroup>
        <NavGroup title="Business" collapsed={collapsed}>
          {businessLinks.map(({ label, icon: Icon }) => {
            const isCustomers = label === "Customers";
            const isSuppliers = label === "Suppliers";
            const isProducts = label === "Products";
            const isInventory = label === "Inventory";
            const isSales = label === "Sales";
            const isPurchasing = label === "Purchases";
            const canSee = Boolean(organizationId && (
              isCustomers ? hasPermission("customers.read", organizationId)
              : isSuppliers ? hasPermission("suppliers.read", organizationId)
              : isProducts ? hasPermission("products.read", organizationId)
              : isInventory ? hasPermission("inventory.read", organizationId)
              : isSales ? hasPermission("sales.reports.read", organizationId) || hasPermission("sales_orders.read", organizationId) || hasPermission("quotations.read", organizationId)
              : isPurchasing ? hasPermission("purchases.read", organizationId)
              : false));
            if (isCustomers || isSuppliers || isProducts || isInventory || isSales || isPurchasing) return canSee ? <SideLink key={label} to={isSales ? "/app/sales" : isPurchasing ? "/app/purchasing" : `/app/${label.toLowerCase()}`} label={label} icon={Icon} collapsed={collapsed} onNavigate={closeMobileNavigation} /> : null;
            return <div key={label} title={`${label} module is not available yet`} className={`flex h-10 cursor-not-allowed items-center gap-3 rounded-lg px-3 text-sm text-sidebar-foreground/35 ${collapsed ? "justify-center px-0" : ""}`}>
            <Icon className="size-[17px] shrink-0" />{!collapsed && <><span className="flex-1">{label}</span><span className="text-[9px] uppercase tracking-wider">Soon</span></>}
          </div>;
          })}
        </NavGroup>
        <NavGroup title="Finance" collapsed={collapsed}>
          {financeLinks.map(({ label, icon: Icon, to, permission }) => organizationId && hasPermission(permission, organizationId)
            ? <SideLink key={label} to={to} label={label} icon={Icon} collapsed={collapsed} onNavigate={closeMobileNavigation} />
            : null)}
        </NavGroup>
        <NavGroup title="Management" collapsed={collapsed}>
          {organizationId && hasPermission("warehouses.read", organizationId) && <SideLink to="/app/warehouses" label="Warehouses" icon={Boxes} collapsed={collapsed} onNavigate={closeMobileNavigation} />}
          {showUsers && <SideLink to="/app/users" label="Team members" icon={Users} collapsed={collapsed} onNavigate={closeMobileNavigation} />}
          {showSettings && <SideLink to="/app/branches" label="Branches" icon={Building2} collapsed={collapsed} onNavigate={closeMobileNavigation} />}
          <div title="Employee management module is not available yet" className={`flex h-10 cursor-not-allowed items-center gap-3 rounded-lg px-3 text-sm text-sidebar-foreground/35 ${collapsed ? "justify-center px-0" : ""}`}><BriefcaseBusiness className="size-[17px]" />{!collapsed && <><span className="flex-1">Employees</span><span className="text-[9px] uppercase tracking-wider">Soon</span></>}</div>
        </NavGroup>
        <NavGroup title="Administration" collapsed={collapsed}>
          {showSettings && <>
            <SideLink to="/app/roles" label="Roles & permissions" icon={ShieldCheck} collapsed={collapsed} onNavigate={closeMobileNavigation} />
            <SideLink to="/app/audit" label="Audit logs" icon={Activity} collapsed={collapsed} onNavigate={closeMobileNavigation} />
          </>}
        </NavGroup>
        <NavGroup title="Settings" collapsed={collapsed}>
          {showSettings && <SideLink to="/app/organization" label="Organization profile" icon={Settings} collapsed={collapsed} onNavigate={closeMobileNavigation} />}
        </NavGroup>
      </nav>

      <div className={`border-t border-sidebar-border p-3 ${collapsed ? "md:px-2" : ""}`}>
        <div className={`flex items-center gap-3 rounded-lg bg-sidebar-accent/60 p-2 ${collapsed ? "md:justify-center md:p-1" : ""}`}>
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/15 text-xs font-semibold text-primary">{user?.full_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase() ?? "BF"}</div>
          {!collapsed && <div className="min-w-0 flex-1"><p className="truncate text-xs font-medium">{user?.full_name}</p><p className="truncate text-[10px] text-sidebar-foreground/50">{user?.email}</p></div>}
          {!collapsed && <button title="Sign out" className="rounded-md p-1.5 text-sidebar-foreground/50 hover:bg-sidebar-accent hover:text-sidebar-foreground" onClick={() => void logout()}><X className="size-4" /></button>}
        </div>
      </div>
    </aside>

    <div className={`flex min-w-0 flex-1 flex-col transition-all duration-200 ${collapsed ? "md:ml-[76px]" : "md:ml-[264px]"}`}>
      <header className="z-20 flex h-[68px] shrink-0 items-center justify-between gap-3 border-b bg-card/90 px-4 backdrop-blur md:px-7">
        <div className="flex min-w-0 items-center gap-3">
          <Button variant="ghost" size="icon" className="shrink-0" aria-label="Toggle navigation" onClick={toggleNavigation}>
            <Menu className="size-[18px] md:hidden" /><span className="hidden md:inline">{collapsed ? <ChevronsRight className="size-[18px]" /> : <ChevronsLeft className="size-[18px]" />}</span>
          </Button>
          <div className="hidden min-w-0 sm:block">
            <p className="truncate text-xs text-muted-foreground">{organizationName}{branchId ? ` / ${branchName}` : ""}</p>
            <div className="mt-0.5 flex items-center gap-1 text-xs font-medium"><span>BizFlow</span>{breadcrumb.map((part) => <span key={part} className="text-muted-foreground"> / {part}</span>)}</div>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {showUsers && <form onSubmit={submitSearch} className="relative hidden lg:block">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <input aria-label="Search users" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search users…" className="h-9 w-52 rounded-lg border bg-background pl-9 pr-3 text-xs outline-none transition focus-visible:ring-2 focus-visible:ring-ring xl:w-64" />
          </form>}
          <details className="relative">
            <summary className="flex size-9 cursor-pointer list-none items-center justify-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-foreground" aria-label="Notifications"><Bell className="size-[17px]" /><span className="sr-only">Notifications</span></summary>
            <div className="absolute right-0 top-11 z-50 w-72 rounded-xl border bg-popover p-4 text-popover-foreground shadow-xl"><p className="text-sm font-semibold">Notifications</p><p className="mt-2 text-xs text-muted-foreground">There are no notifications to show.</p></div>
          </details>
          <Button variant="ghost" size="icon" aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`} onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
            {theme === "light" ? <Moon className="size-[17px]" /> : <Sun className="size-[17px]" />}
          </Button>
          <details className="relative">
            <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg p-1.5 transition hover:bg-muted"><span className="flex size-8 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">{user?.full_name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase() ?? "BF"}</span><ChevronDown className="hidden size-3.5 text-muted-foreground sm:block" /><span className="sr-only">User menu</span></summary>
            <div className="absolute right-0 top-11 z-50 w-56 rounded-xl border bg-popover p-2 text-popover-foreground shadow-xl">
              <div className="border-b px-2 pb-2"><p className="truncate text-xs font-medium">{user?.full_name}</p><p className="truncate text-[10px] text-muted-foreground">{user?.email}</p></div>
              <Link to="/profile" className="mt-1 block rounded-md px-2 py-2 text-xs hover:bg-muted">Account settings</Link>
              <Link to="/app/organization" className="block rounded-md px-2 py-2 text-xs hover:bg-muted">Organization settings</Link>
              <button onClick={() => void logout()} className="w-full rounded-md px-2 py-2 text-left text-xs text-destructive hover:bg-muted">Sign out</button>
            </div>
          </details>
        </div>
      </header>
      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1600px] p-4 sm:p-6 xl:p-8"><Outlet /></div>
      </main>
      <footer className="hidden h-8 shrink-0 items-center border-t px-7 text-[10px] text-muted-foreground md:flex"><span>BizFlow ERP</span><span className="mx-2">·</span><span>{organizationName}</span><span className="ml-auto">Secure organization workspace</span></footer>
    </div>
  </div>;
}
