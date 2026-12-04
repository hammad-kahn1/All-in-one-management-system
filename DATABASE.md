# Database Foundation

## PostgreSQL service

`docker-compose.yml` defines a PostgreSQL 17 Alpine service with a persistent named volume, configurable database/user/password, host port mapping, and `pg_isready` health check. The Compose defaults and `.env.example` values are for local development only. `.env` is excluded by `.gitignore`.

The backend connects asynchronously with SQLAlchemy using `postgresql+asyncpg`. Set `DATABASE_URL` to override the composed URL. When it is blank, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT` are used to build it. `POSTGRES_HOST` defaults to `127.0.0.1` for a backend running on the host.

## Tables and tenant ownership

| Table | Ownership and key rules |
| --- | --- |
| `organizations` | Tenant root; globally unique slug. |
| `branches` | Belongs to one organization; branch name and code are unique within it. |
| `users` | Global identity; email is unique case-insensitively. Organization access is granted by membership. |
| `memberships` | Links a user to one organization; one membership per organization/user pair. |
| `roles` | Organization-scoped; role name is unique within the organization. |
| `permissions` | Global permission-key catalog. |
| `role_permissions` | Unique role/permission pair. |
| `user_roles` | Assigns a role to a membership, optionally at a branch. Composite foreign keys require the membership, role, and branch to belong to the same organization. |
| `audit_logs` | Organization-owned; organization deletion is restricted while audit history exists; user deletion preserves the audit row and clears its user reference. |
| `customer_categories`, `supplier_categories` | Tenant-owned labels with organization-scoped unique names; referenced categories cannot be deleted. |
| `customers`, `suppliers` | Tenant-owned profiles with organization-scoped unique codes, category composite foreign keys, search/filter indexes, and soft archive timestamps. |
| `customer_addresses`, `supplier_addresses` | Tenant-composite parent foreign keys; partial unique indexes allow one default billing and shipping address per profile. |
| `customer_contacts`, `supplier_contacts` | Tenant-composite parent foreign keys; partial unique indexes allow one primary contact per profile. |
| `customer_notes`, `supplier_notes` | Append-only tenant notes with creation time and nullable author reference. |
| `sales_sequences` | Organization/document sequence, optionally branch-specific; organization row locking serializes number generation. |
| `quotations`, `quotation_items` | Tenant-scoped quote snapshots linked to customers and products. |
| `sales_orders`, `sales_order_items` | Tenant/branch-scoped order snapshots with warehouse/product references constrained by organization. |
| `invoices`, `invoice_items` | Customer/organization snapshots and finalized line amounts. |
| `payments`, `payment_allocations` | Payment records and tenant-scoped many-to-many allocations against invoices. |
| `credit_notes`, `credit_note_items` | Issued invoice credits and description snapshots. |
| `sales_returns`, `sales_return_items`, `refunds` | Return lifecycle, condition/restock intent, and refund records. |
| `account_categories` | Tenant-owned reporting groups for ledger accounts; code and name unique within the organization. |
| `accounts` | Organization chart of accounts with optional parent/category composite foreign keys, a unique system role per tenant, opening balances, and posting/active flags. |
| `accounting_sequences` | Organization/document journal number sequence, optionally branch-specific; the organization row is locked before advancing it. |
| `journal_entries` | Balanced double-entry headers with status, source document reference, idempotency key, totals, and reversal linkage. |
| `journal_lines` | Tenant-composite lines referencing accounts; each line has exactly one non-zero debit or credit. |
| `financial_years`, `accounting_periods` | Tenant-owned fiscal years and posting periods with date/status constraints and organization-scoped overlap controls. |
| `tax_categories`, `tax_rates` | Organization-defined tax grouping and percentage rates; category references use composite tenant foreign keys. |
| `bank_accounts` | Cash/bank records mapped to tenant posting accounts and optional branches, with organization-scoped unique names and accounts. |
| `bank_statement_lines` | Statement lines for reconciliation, with a nullable matched journal entry, status constraint, and partial unique external-id index. |
| `hr_departments`, `hr_employees`, `hr_employee_history` | Tenant departments, branch-linked employee profiles, and append-only employment events. |
| `hr_attendance`, `hr_leave_types`, `hr_leave_requests` | Explicit daily attendance, organization-configured leave types, and approval workflow. |
| `hr_salary_structures`, `hr_payroll_runs`, `hr_payroll_lines` | Decimal salary inputs, uniquely scoped monthly runs, and immutable finalized payroll snapshots. |
| `hr_employee_loans` | Approved principal, installment, outstanding balance, and payroll-linked repayment history. |

All IDs are UUIDs. Created/updated timestamps are timezone-aware. PostgreSQL `JSONB` stores audit metadata and `INET` stores IP addresses. Foreign keys use cascade behavior for owned data and restrictive behavior where deleting a referenced branch or audit history would be unsafe. User email uniqueness uses a unique index on `lower(email)`.

Organization IDs are stored on tenant-owned records and included in relevant indexes and assignment constraints. Composite foreign keys prevent assigning a role or branch from a different tenant. Row-Level Security is not enabled; add and validate policies alongside authenticated transaction context before relying on RLS.

## Migrations

Alembic is configured for async SQLAlchemy in `alembic/env.py`. All models are imported into shared metadata. Revisions add inventory (`0005_product_inventory`), sales (`0006_sales`), purchasing (`0007_purchasing`), accounting (`0008_accounting`), accounting controls (`0009_accounting_controls`), and HR/payroll (`0010_hr_payroll`). `0010_hr_payroll` creates only HR tables and leaves existing records intact. Apply with `alembic upgrade head` after PostgreSQL is available.

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
alembic current
```

To reverse the initial migration in a disposable development database:

```bash
alembic downgrade base
```

Review migrations before applying them to any database containing data. Never delete or rewrite an applied revision; add a new revision for later schema changes.

## Seed data

Run `python -m app.db.seed` from `backend/`. It is idempotent and creates a demo organization, an HQ branch, a global permission catalog, and eight system roles. It creates no user account and no default password.
Rerun the seed after application upgrades that add permission keys; it fills missing permission assignments for existing development system roles, including `accounting.read`, `accounting.post`, `accounting.manage`, `accounting.reports.export`, `accounting.receivables.manage`, `accounting.payables.manage`, `accounting.bank.manage`, `accounting.bank.reconcile`, `accounting.periods.manage`, `accounting.periods.reopen`, and `accounting.tax.manage`.

## Tests

Install `requirements-dev.txt` and run `pytest -q` from `backend/`. Database tests require PostgreSQL and use a unique temporary schema. The fixture drops only that generated schema after each test; it does not clear application tables or substitute SQLite. Set `TEST_DATABASE_URL` to a separate disposable PostgreSQL test database for extra isolation.
# Step 6 product and inventory tables

Revision `0005_product_inventory` adds organization-scoped product categories, brands, units, products, variants and images; warehouses and storage locations; stock balances and the immutable stock movement ledger; adjustment headers/items; transfer headers/items; reservations; and reorder rules. Composite foreign keys tie organization-owned rows together, SKU/barcode/code uniqueness is organization-scoped, and stock quantities use `NUMERIC(18,4)` while prices/costs use `NUMERIC(18,6)`.

The `stock_balances` table is a projection updated transactionally with a corresponding movement; application code must only change it through the inventory posting service. A PostgreSQL trigger rejects movement edits/deletes. Verify the revision is on the development database before using the inventory API: `cd backend && alembic upgrade head`. The Step 6 migration was not applied in the current environment because PostgreSQL was unavailable.
