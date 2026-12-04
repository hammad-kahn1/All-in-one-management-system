import { lazy, Suspense } from "react";
import type { ReactNode } from "react";
import { createBrowserRouter } from "react-router-dom";
import { RootLayout } from "@/layouts/RootLayout";
import { HomePage } from "@/pages/HomePage";
import { LoginPage } from "@/pages/auth/LoginPage";
import { RegisterPage } from "@/pages/auth/RegisterPage";
import { ForgotPasswordPage } from "@/pages/auth/ForgotPasswordPage";
import { ResetPasswordPage } from "@/pages/auth/ResetPasswordPage";
import { VerifyEmailPage } from "@/pages/auth/VerifyEmailPage";
import { OnboardingPage } from "@/pages/auth/OnboardingPage";
import { UnauthorizedPage } from "@/pages/auth/UnauthorizedPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { AcceptInvitePage } from "@/pages/auth/AcceptInvitePage";
import { ProtectedRoute } from "@/auth/ProtectedRoute";
import { WorkspaceProvider } from "@/dashboard/WorkspaceContext";
import { DashboardLayout } from "@/dashboard/DashboardLayout";
import { WorkspacePermission } from "@/dashboard/WorkspacePermission";
import { Navigate } from "react-router-dom";

const DashboardPage = lazy(() => import("@/dashboard/pages/DashboardPage").then((module) => ({ default: module.DashboardPage })));
const MembersPage = lazy(() => import("@/dashboard/pages/MembersPage").then((module) => ({ default: module.MembersPage })));
const RolesPage = lazy(() => import("@/dashboard/pages/RolesPage").then((module) => ({ default: module.RolesPage })));
const AuditPageView = lazy(() => import("@/dashboard/pages/AuditPage").then((module) => ({ default: module.AuditPageView })));
const OrganizationPage = lazy(() => import("@/dashboard/pages/OrganizationPage").then((module) => ({ default: module.OrganizationPage })));
const BranchesPage = lazy(() => import("@/dashboard/pages/BranchesPage").then((module) => ({ default: module.BranchesPage })));
const CRMListPage = lazy(() => import("@/crm/CRMListPage").then((module) => ({ default: module.CRMListPage })));
const CRMFormPage = lazy(() => import("@/crm/CRMFormPage").then((module) => ({ default: module.CRMFormPage })));
const CRMDetailPage = lazy(() => import("@/crm/CRMDetailPage").then((module) => ({ default: module.CRMDetailPage })));
const CRMCategoriesPage = lazy(() => import("@/crm/CRMCategoriesPage").then((module) => ({ default: module.CRMCategoriesPage })));
const ProductsPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.ProductsPage })));
const WarehousesPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.WarehousesPage })));
const InventoryPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.InventoryPage })));
const StockMovementsPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.StockMovementsPage })));
const ProductTaxonomyPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.ProductTaxonomyPage })));
const InventoryWorkflowsPage = lazy(() => import("@/inventory/InventoryPages").then((module) => ({ default: module.InventoryWorkflowsPage })));
const SalesPage = lazy(() => import("@/sales/SalesPages").then((module) => ({ default: module.SalesPage })));
const PurchasingPage = lazy(() => import("@/purchasing/PurchasingPages").then((module) => ({ default: module.PurchasingPage })));
const AccountingPage = lazy(() => import("@/accounting/AccountingPages").then((module) => ({ default: module.AccountingPage })));
const HRPage = lazy(() => import("@/hr/HRPages").then((module) => ({ default: module.HRPage })));

function LazyPage({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="h-48 animate-pulse rounded-xl border bg-card" aria-label="Loading page" />}>
    {children}
  </Suspense>;
}

const routerRoutes = [
  {
    path: "/",
    element: <RootLayout />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "accept-invite", element: <AcceptInvitePage /> },
      { path: "login", element: <LoginPage /> },
      { path: "register", element: <RegisterPage /> },
      { path: "forgot-password", element: <ForgotPasswordPage /> },
      { path: "reset-password", element: <ResetPasswordPage /> },
      { path: "verify-email", element: <VerifyEmailPage /> },
      { path: "onboarding", element: <OnboardingPage /> },
      { path: "unauthorized", element: <UnauthorizedPage /> },
      { path: "profile", element: <ProtectedRoute><ProfilePage /></ProtectedRoute> },
    ],
  },
  {
    path: "/app",
    element: <ProtectedRoute><WorkspaceProvider><DashboardLayout /></WorkspaceProvider></ProtectedRoute>,
    children: [
      { index: true, element: <WorkspacePermission permission="dashboard.read"><LazyPage><DashboardPage /></LazyPage></WorkspacePermission> },
      { path: "users", element: <WorkspacePermission permission="users.read"><LazyPage><MembersPage /></LazyPage></WorkspacePermission> },
      { path: "roles", element: <WorkspacePermission permission="settings.manage" branchScoped={false}><LazyPage><RolesPage /></LazyPage></WorkspacePermission> },
      { path: "audit", element: <WorkspacePermission permission="settings.manage" branchScoped={false}><LazyPage><AuditPageView /></LazyPage></WorkspacePermission> },
      { path: "organization", element: <WorkspacePermission permission="settings.manage" branchScoped={false}><LazyPage><OrganizationPage /></LazyPage></WorkspacePermission> },
      { path: "branches", element: <WorkspacePermission permission="settings.manage" branchScoped={false}><LazyPage><BranchesPage /></LazyPage></WorkspacePermission> },
      { path: "hr", element: <WorkspacePermission permission="employees.read" branchScoped={false}><LazyPage><HRPage /></LazyPage></WorkspacePermission> },
      { path: "hr/employees", element: <WorkspacePermission permission="employees.read" branchScoped={false}><LazyPage><HRPage page="employees" /></LazyPage></WorkspacePermission> },
      { path: "hr/departments", element: <WorkspacePermission permission="hr.departments.manage" branchScoped={false}><LazyPage><HRPage page="departments" /></LazyPage></WorkspacePermission> },
      { path: "hr/attendance", element: <WorkspacePermission permission="employees.read" branchScoped={false}><LazyPage><HRPage page="attendance" /></LazyPage></WorkspacePermission> },
      { path: "hr/leave", element: <WorkspacePermission permission="employees.read" branchScoped={false}><LazyPage><HRPage page="leave" /></LazyPage></WorkspacePermission> },
      { path: "hr/payroll", element: <WorkspacePermission permission="payroll.manage" branchScoped={false}><LazyPage><HRPage page="payroll" /></LazyPage></WorkspacePermission> },
      { path: "hr/loans", element: <WorkspacePermission permission="hr.loans.manage" branchScoped={false}><LazyPage><HRPage page="loans" /></LazyPage></WorkspacePermission> },
      { path: "hr/self-service", element: <WorkspacePermission permission="hr.self_service" branchScoped={false}><LazyPage><HRPage page="self-service" /></LazyPage></WorkspacePermission> },
      { path: "hr/reports", element: <WorkspacePermission permission="reports.export" branchScoped={false}><LazyPage><HRPage page="reports" /></LazyPage></WorkspacePermission> },
      { path: "hr/notifications", element: <WorkspacePermission permission="notifications.read" branchScoped={false}><LazyPage><HRPage page="notifications" /></LazyPage></WorkspacePermission> },
      { path: "customers", element: <WorkspacePermission permission="customers.read" branchScoped={false}><LazyPage><CRMListPage kind="customers" /></LazyPage></WorkspacePermission> },
      { path: "customers/categories", element: <WorkspacePermission permission="customers.read" branchScoped={false}><LazyPage><CRMCategoriesPage kind="customers" /></LazyPage></WorkspacePermission> },
      { path: "customers/new", element: <WorkspacePermission permission="customers.create" branchScoped={false}><LazyPage><CRMFormPage kind="customers" /></LazyPage></WorkspacePermission> },
      { path: "customers/:recordId/edit", element: <WorkspacePermission permission="customers.update" branchScoped={false}><LazyPage><CRMFormPage kind="customers" /></LazyPage></WorkspacePermission> },
      { path: "customers/:recordId", element: <WorkspacePermission permission="customers.read" branchScoped={false}><LazyPage><CRMDetailPage kind="customers" /></LazyPage></WorkspacePermission> },
      { path: "suppliers", element: <WorkspacePermission permission="suppliers.read" branchScoped={false}><LazyPage><CRMListPage kind="suppliers" /></LazyPage></WorkspacePermission> },
      { path: "suppliers/categories", element: <WorkspacePermission permission="suppliers.read" branchScoped={false}><LazyPage><CRMCategoriesPage kind="suppliers" /></LazyPage></WorkspacePermission> },
      { path: "suppliers/new", element: <WorkspacePermission permission="suppliers.create" branchScoped={false}><LazyPage><CRMFormPage kind="suppliers" /></LazyPage></WorkspacePermission> },
      { path: "suppliers/:recordId/edit", element: <WorkspacePermission permission="suppliers.update" branchScoped={false}><LazyPage><CRMFormPage kind="suppliers" /></LazyPage></WorkspacePermission> },
      { path: "suppliers/:recordId", element: <WorkspacePermission permission="suppliers.read" branchScoped={false}><LazyPage><CRMDetailPage kind="suppliers" /></LazyPage></WorkspacePermission> },
      { path: "products", element: <WorkspacePermission permission="products.read" branchScoped={false}><LazyPage><ProductsPage /></LazyPage></WorkspacePermission> },
      { path: "products/categories", element: <WorkspacePermission permission="products.read" branchScoped={false}><LazyPage><ProductTaxonomyPage /></LazyPage></WorkspacePermission> },
      { path: "warehouses", element: <WorkspacePermission permission="warehouses.read" branchScoped={false}><LazyPage><WarehousesPage /></LazyPage></WorkspacePermission> },
      { path: "inventory", element: <WorkspacePermission permission="inventory.read" branchScoped={false}><LazyPage><InventoryPage /></LazyPage></WorkspacePermission> },
      { path: "inventory/operations", element: <WorkspacePermission permission="inventory.read" branchScoped={false}><LazyPage><StockMovementsPage /></LazyPage></WorkspacePermission> },
      { path: "inventory/movements", element: <WorkspacePermission permission="inventory.read" branchScoped={false}><LazyPage><StockMovementsPage /></LazyPage></WorkspacePermission> },
      { path: "inventory/workflows", element: <WorkspacePermission permission="inventory.read" branchScoped={false}><LazyPage><InventoryWorkflowsPage /></LazyPage></WorkspacePermission> },
      { path: "sales", element: <WorkspacePermission permission="sales.reports.read" branchScoped={false}><LazyPage><SalesPage page="dashboard" /></LazyPage></WorkspacePermission> },
      { path: "sales/quotations", element: <WorkspacePermission permission="quotations.read" branchScoped={false}><LazyPage><SalesPage page="quotations" /></LazyPage></WorkspacePermission> },
      { path: "sales/quotations/new", element: <WorkspacePermission permission="quotations.create" branchScoped={false}><LazyPage><SalesPage page="quotation-new" /></LazyPage></WorkspacePermission> },
      { path: "sales/quotations/:id", element: <WorkspacePermission permission="quotations.read" branchScoped={false}><LazyPage><SalesPage page="detail" resource="quotations" /></LazyPage></WorkspacePermission> },
      { path: "sales/orders", element: <WorkspacePermission permission="sales_orders.read" branchScoped={false}><LazyPage><SalesPage page="sales-orders" /></LazyPage></WorkspacePermission> },
      { path: "sales/orders/new", element: <WorkspacePermission permission="sales_orders.create" branchScoped={false}><LazyPage><SalesPage page="order-new" /></LazyPage></WorkspacePermission> },
      { path: "sales/orders/:id", element: <WorkspacePermission permission="sales_orders.read" branchScoped={false}><LazyPage><SalesPage page="detail" resource="sales-orders" /></LazyPage></WorkspacePermission> },
      { path: "sales/invoices", element: <WorkspacePermission permission="invoices.read" branchScoped={false}><LazyPage><SalesPage page="invoices" /></LazyPage></WorkspacePermission> },
      { path: "sales/invoices/new", element: <WorkspacePermission permission="invoices.create" branchScoped={false}><LazyPage><SalesPage page="invoice-new" /></LazyPage></WorkspacePermission> },
      { path: "sales/invoices/:id", element: <WorkspacePermission permission="invoices.read" branchScoped={false}><LazyPage><SalesPage page="detail" resource="invoices" /></LazyPage></WorkspacePermission> },
      { path: "sales/payments", element: <WorkspacePermission permission="payments.read" branchScoped={false}><LazyPage><SalesPage page="payments" /></LazyPage></WorkspacePermission> },
      { path: "sales/payments/new", element: <WorkspacePermission permission="payments.create" branchScoped={false}><LazyPage><SalesPage page="payment-new" /></LazyPage></WorkspacePermission> },
      { path: "sales/payments/:id", element: <WorkspacePermission permission="payments.read" branchScoped={false}><LazyPage><SalesPage page="detail" resource="payments" /></LazyPage></WorkspacePermission> },
      { path: "sales/returns", element: <WorkspacePermission permission="sales_returns.read" branchScoped={false}><LazyPage><SalesPage page="sales-returns" /></LazyPage></WorkspacePermission> },
      { path: "sales/returns/new", element: <WorkspacePermission permission="sales_returns.create" branchScoped={false}><LazyPage><SalesPage page="return-new" /></LazyPage></WorkspacePermission> },
      { path: "sales/returns/:id", element: <WorkspacePermission permission="sales_returns.read" branchScoped={false}><LazyPage><SalesPage page="detail" resource="sales-returns" /></LazyPage></WorkspacePermission> },
      { path: "sales/statements/:customerId", element: <WorkspacePermission permission="sales.reports.read" branchScoped={false}><LazyPage><SalesPage page="statements" /></LazyPage></WorkspacePermission> },
      { path: "purchasing", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="dashboard" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/requisitions", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="requisitions" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/requisitions/new", element: <WorkspacePermission permission="purchases.create" branchScoped={false}><LazyPage><PurchasingPage page="requisition-new" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/requisitions/:id", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="detail" resource="purchase-requisitions" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/orders", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="purchase-orders" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/orders/new", element: <WorkspacePermission permission="purchases.create" branchScoped={false}><LazyPage><PurchasingPage page="order-new" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/orders/:id", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="detail" resource="purchase-orders" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/receipts", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="goods-receipts" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/bills", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="supplier-bills" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/bills/new", element: <WorkspacePermission permission="purchases.create" branchScoped={false}><LazyPage><PurchasingPage page="bill-new" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/bills/:id", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="detail" resource="supplier-bills" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/payments", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="supplier-payments" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/payments/new", element: <WorkspacePermission permission="purchases.pay" branchScoped={false}><LazyPage><PurchasingPage page="payment-new" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/returns", element: <WorkspacePermission permission="purchases.read" branchScoped={false}><LazyPage><PurchasingPage page="purchase-returns" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/returns/new", element: <WorkspacePermission permission="purchases.return" branchScoped={false}><LazyPage><PurchasingPage page="return-new" /></LazyPage></WorkspacePermission> },
      { path: "purchasing/suppliers/:supplierId/performance", element: <WorkspacePermission permission="purchases.reports.read" branchScoped={false}><LazyPage><PurchasingPage page="supplier-performance" /></LazyPage></WorkspacePermission> },
      { path: "accounting", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="dashboard" /></LazyPage></WorkspacePermission> },
      { path: "accounting/accounts", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="accounts" /></LazyPage></WorkspacePermission> },
      { path: "accounting/accounts/new", element: <WorkspacePermission permission="accounting.manage" branchScoped={false}><LazyPage><AccountingPage page="account-new" /></LazyPage></WorkspacePermission> },
      { path: "accounting/accounts/:id/edit", element: <WorkspacePermission permission="accounting.manage" branchScoped={false}><LazyPage><AccountingPage page="account-edit" /></LazyPage></WorkspacePermission> },
      { path: "accounting/categories", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="categories" /></LazyPage></WorkspacePermission> },
      { path: "accounting/journals", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="journals" /></LazyPage></WorkspacePermission> },
      { path: "accounting/journals/new", element: <WorkspacePermission permission="accounting.post" branchScoped={false}><LazyPage><AccountingPage page="journal-new" /></LazyPage></WorkspacePermission> },
      { path: "accounting/journals/:id", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="journal-detail" /></LazyPage></WorkspacePermission> },
      { path: "accounting/reports", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="reports" /></LazyPage></WorkspacePermission> },
      { path: "accounting/trial-balance", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="trial-balance" /></LazyPage></WorkspacePermission> },
      { path: "accounting/ledger", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="ledger" /></LazyPage></WorkspacePermission> },
      { path: "accounting/profit-loss", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="profit-loss" /></LazyPage></WorkspacePermission> },
      { path: "accounting/balance-sheet", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="balance-sheet" /></LazyPage></WorkspacePermission> },
      { path: "accounting/receivables", element: <WorkspacePermission permission="accounting.receivables.manage" branchScoped={false}><LazyPage><AccountingPage page="receivables" /></LazyPage></WorkspacePermission> },
      { path: "accounting/payables", element: <WorkspacePermission permission="accounting.payables.manage" branchScoped={false}><LazyPage><AccountingPage page="payables" /></LazyPage></WorkspacePermission> },
      { path: "accounting/cash-bank", element: <WorkspacePermission permission="accounting.bank.manage" branchScoped={false}><LazyPage><AccountingPage page="cash-bank" /></LazyPage></WorkspacePermission> },
      { path: "accounting/reconciliation", element: <WorkspacePermission permission="accounting.bank.reconcile" branchScoped={false}><LazyPage><AccountingPage page="reconciliation" /></LazyPage></WorkspacePermission> },
      { path: "accounting/tax", element: <WorkspacePermission permission="accounting.tax.manage" branchScoped={false}><LazyPage><AccountingPage page="tax" /></LazyPage></WorkspacePermission> },
      { path: "accounting/periods", element: <WorkspacePermission permission="accounting.periods.manage" branchScoped={false}><LazyPage><AccountingPage page="periods" /></LazyPage></WorkspacePermission> },
      { path: "accounting/cash-flow", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="cash-flow" /></LazyPage></WorkspacePermission> },
      { path: "accounting/journal-report", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="journal-report" /></LazyPage></WorkspacePermission> },
      { path: "accounting/tax-summary", element: <WorkspacePermission permission="accounting.read" branchScoped={false}><LazyPage><AccountingPage page="tax-summary" /></LazyPage></WorkspacePermission> },
    ],
  },
  { path: "/dashboard", element: <Navigate to="/app" replace /> },
];

export const router = createBrowserRouter(routerRoutes);
