# Backend Architecture

## Persistence layers

```text
FastAPI route
    └── request-scoped AsyncSession dependency
          └── async_sessionmaker
                └── async SQLAlchemy engine (asyncpg)
                      └── PostgreSQL
```

- `app/core/config.py` loads typed environment settings with Pydantic Settings.
- `app/core/database.py` owns the async engine and session factory.
- `app/db/base.py` defines declarative metadata, UUID primary keys, timestamp columns, and constraint naming.
- `app/db/session.py` exports the request session dependency.
- `app/models/` contains the organization, branch, user, membership, role, permission, assignment, and audit mappings.
- `app/db/seed.py` provides idempotent local seed data.
- `alembic/` contains async migration configuration and the initial revision.
- `app/auth/dependencies.py` resolves signed-in identity, active tenant membership, branch scope, and persisted RBAC permissions for protected requests.
- `app/api/sales.py` contains tenant-scoped quotation, order, invoice, payment, credit, return, refund, and statement routes. Inventory writes call the existing `app.services.inventory.post_movement` service.
- `app/models/sales.py` maps transaction snapshots and financial events; `app/schemas/sales.py` validates incoming money, quantity, allocation and return data.
- `app/api/accounting.py` exposes organization-scoped chart of accounts, categories, journals, fiscal periods, tax configuration, bank reconciliation, receivables/payables reporting, and financial statements.
- `app/models/accounting.py` maps accounts, categories, journal headers/lines, numbering, fiscal years/periods, tax categories/rates, bank accounts, and statement lines; `app/services/accounting.py` owns posting validation, period enforcement, default chart seeding, report aggregation, ageing/statements, reconciliation, and source-document auto-posting.
- `app/api/hr.py` enforces tenant, branch, and permission scope for employees, attendance, leave, salary, payroll, loans, and employee self-service. `app/models/hr.py` maps auditable employee state, configured compensation, approval records, and payroll snapshots.

## Sales transaction boundaries

Document numbering locks the organization row before advancing an organization or branch sequence. Order confirmation reserves stock through the inventory ledger within the request transaction. Fulfillment posts a stock issue and reduces its reservation atomically; cancellation posts release movements for unused reservations. Payment allocation locks the payment and invoices, checks customer/currency and remaining amounts, records allocations, and recalculates invoice state. Returns create credits only after approval; suitable goods restock only through a stock receipt movement after return receipt. Sales routes do not write stock balances directly.

## Accounting transaction boundaries

Journal creation validates that each line has exactly one non-zero side and that total debits equal total credits before advancing an organization-scoped journal sequence. Posting accounts must belong to the tenant, be active, allow posting, and must not be parent accounts. The organization row is locked before number generation; journal posting never edits source-document records.

Reports derive balances from journal lines whose entry status is `posted` or `reversed`. Reversing a posted entry creates a mirrored posted entry and marks the original as `reversed`, so the two net to zero. Source-document integration (sales invoices, customer payments, supplier bills, and supplier payments) is idempotent by source type/id/journal type and silently skips posting when required role-mapped accounts are absent, keeping non-accounting modules usable before the chart is configured. Reads require `accounting.read`; journal writes and reversals require `accounting.post`; chart/category/default setup requires `accounting.manage`. Fiscal period management uses `accounting.periods.manage`, reopening uses `accounting.periods.reopen`, tax configuration uses `accounting.tax.manage`, bank setup/cash/transfers use `accounting.bank.manage`, and reconciliation uses `accounting.bank.reconcile`. Receivables and payables reports are separately gated so reporting access can be delegated without journal-posting rights.

Fiscal periods add a posting guard: once an organization has periods, every posted journal must fall inside an open period. Closed or locked periods reject posting, while drafts can still be prepared. Bank reconciliation matches whole statement lines to posted journals touching the mapped bank account when the cash movement and amount agree within a ±14-day window; unmatching clears only the reconciliation link. Reports remain derived from the journal ledger and never mutate source documents.
- `app/api/management.py` serves tenant-scoped dashboard and administration data for members, roles, permissions, organization settings, branches, and audit history.
- `app/services/audit.py` writes audit events in the same transaction as the administrative change.
- `app/api/crm.py` serves organization-scoped customer/supplier profiles, categories, related data, archive/restore, and CSV/XLSX import/export.

FastAPI disposes the shared engine during application shutdown. Each request gets a session that is closed when the dependency finishes. The API health route reports process health; readiness executes `SELECT 1` and returns a generic 503 response when PostgreSQL is unavailable. Connection strings and database exception details are not returned to clients.

## Tenant isolation

Users are global identities; organization access is represented by `Membership`. Organization-scoped entities carry `organization_id`. Composite foreign keys on role assignments ensure that the membership, role, and optional branch all belong to the same organization. Administrative API dependencies resolve the organization from the request path and verify active membership and server-stored permissions. Branch-scoped requests also validate active branch ownership and the caller's assignment scope. Queries added in future services must also filter by the authenticated tenant; database constraints do not replace authorization checks.

## Dashboard and administration scope

The dashboard returns active member/branch counts, a permission-gated active customer count, recent organization audit events, and month-to-date revenue, expenses, and net profit for roles with `accounting.read`. Employee and product metrics remain marked unavailable until wired to their source modules; no estimates are generated. The dashboard contract can carry real performance series once those endpoints are implemented.

Member records omit password hashes and session/token data. Role APIs prevent edits/deletion to system roles and prevent users from granting permissions they do not possess. Organization and branch changes, invitations, role updates, and membership state changes are written to the tenant audit log. Audit listing is read-only through the normal administration API.

The React workspace keeps only organization/branch selection and visual preferences in local storage. Access tokens remain in memory and refresh tokens remain in HttpOnly cookies. Client permission checks only shape navigation; FastAPI authorization remains the enforcement point.

The schema is prepared for future PostgreSQL Row-Level Security because tenant tables expose explicit organization ownership. RLS policies are intentionally not enabled until request transaction context, policy coverage, and migration behavior can be implemented and tested together.

## Scope

Customer and supplier profiles use separate organization-owned tables with generated codes unique within each tenant. Categories and addresses, contacts, and notes live in related tables. Composite foreign keys include `organization_id`, so children and categories cannot be attached across tenants. CRM routes filter using the organization validated by membership and server-side RBAC. Archive operations set `archived_at`; the CRM API does not hard-delete profiles, preserving future transaction references.

CSV imports validate rows and report rejections; valid rows are inserted together. OpenPyXL generates XLSX exports. No balances or transaction history are calculated until real sales, invoice, payment, and purchasing data exists. Other business transaction modules, notification delivery, logo file storage, and full production operations tooling remain outside the current scope.
# Step 6 inventory service boundaries

Product catalog and warehouse data are organization-owned. Inventory writes go through `app.services.inventory.post_movement`, which validates tenant ownership and compatible units, serializes writes with an organization row lock, locks the stock balance, validates available stock, and appends an idempotent movement alongside the balance projection update. The database migration protects the ledger against update/delete. Product, inventory and warehouse HTTP routes are in `app/api/inventory.py`; permission checks use the existing `require_permission` dependency. The initial weighted-average cost is maintained by warehouse/product/variant/location balance; accounting integration remains out of scope.
