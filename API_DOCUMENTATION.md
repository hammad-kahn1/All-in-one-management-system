# BizFlow API

## Sales, invoicing and payments (Step 7)

Paths below are relative to `/api/v1`. Protected operations require `organization_id` and the matching persisted RBAC permission. Sales keys include `quotations.*`, `sales_orders.*`, `invoices.*`, `payments.*`, `sales_returns.*`, `credit_notes.create`, and `sales.reports.read`. Rerun `python -m app.db.seed` after upgrading to install these permission keys and default grants.

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/quotations` | List or create a draft quotation. |
| GET/PUT | `/quotations/{id}` | Read/update a draft. |
| POST/GET | `/quotations/{id}/duplicate`, `/pdf` | Duplicate with an idempotency key or render a printable quotation. |
| POST | `/quotations/{id}/send`, `/accept`, `/reject`, `/convert` | Quote lifecycle and order conversion. |
| GET/POST | `/sales-orders` | List or create a draft order. |
| GET/PUT | `/sales-orders/{id}` | Read/update a draft order. |
| POST | `/sales-orders/{id}/confirm`, `/fulfill`, `/cancel` | Reserve, issue, or release stock via the inventory ledger. |
| GET/POST | `/invoices` | List/create invoices directly or from orders. |
| GET | `/invoices/{id}`, `/invoices/{id}/pdf` | Invoice balances and printable PDF. |
| POST | `/invoices/{id}/issue`, `/cancel`, `/email` | Issue/cancel eligible drafts or send configured SMTP notice. |
| GET/POST | `/payments` | List or record customer payments. |
| GET | `/payments/{id}` | Read payment, allocation, and refund history. |
| POST | `/payments/{id}/allocate`, `/reverse`, `/refund` | Allocate, reverse, or record refund. |
| GET/POST | `/credit-notes` | List or issue a credit note. |
| GET/POST | `/sales-returns` | List or create return requests. |
| POST | `/sales-returns/{id}/approve`, `/receive`, `/refund` | Approve, receive/restock eligible goods, and refund. |
| GET | `/customers/{id}/statement?format=json\|csv\|pdf` | Customer statement. |
| GET | `/sales/reports/summary` | Database-backed sales KPIs and monthly confirmed order totals. |

See `SALES_DOCUMENTATION.md`, `INVOICING_DOCUMENTATION.md`, `PAYMENT_DOCUMENTATION.md`, and `RETURNS_DOCUMENTATION.md` for workflows and scope notes.

## HR and payroll (Step 10)

Routes are under `/api/v1/hr` and require `organization_id`. Employee records use `employees.read` and `employees.manage`; departmental, attendance, leave, salary, payroll approval, payroll processing, loan, and self-service actions have separate HR permissions. HR tables are created by Alembic revision `0010_hr_payroll`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/hr/employees` | Search and paginate employees or register an employee. |
| GET | `/hr/employees/{id}` | Employee profile and change history. |
| PATCH | `/hr/employees/{id}/status` | Activate, suspend, resign, or terminate. |
| GET/POST | `/hr/departments` | List or create departments. |
| GET/POST | `/hr/attendance` | Report explicit attendance or record a check-in/out pair. |
| GET/POST | `/hr/leave-types` | List or configure leave policies. |
| GET/POST | `/hr/leave-requests` | List or create applications. |
| PATCH | `/hr/leave-requests/{id}/review` | Approve or reject a pending request. |
| POST | `/hr/self/leave-requests` | Apply for leave for the authenticated employee. |
| POST | `/hr/salary-structures` | Configure an effective salary structure. |
| GET/POST | `/hr/payroll-runs` | List runs or calculate a complete calendar month. |
| PATCH/POST | `/hr/payroll-runs/{id}/approve`, `/finalize` | Approve and post a payroll journal. |
| POST/PATCH | `/hr/loans`, `/hr/loans/{id}/approve` | Request and approve a loan or advance. |
| GET | `/hr/self` | Linked employee's profile, attendance, leave, and finalized payslips. |

Payroll finalization requires organization account roles `payroll_expense`, `payroll_payable`, and, for deductions, `payroll_deductions_payable`. See `BIZFLOW_HR_PAYROLL_DOCUMENTATION.md` for calculation rules and limitations.

## Accounting and finance (Step 9)

All routes are under `/api/v1` and require `organization_id`. Reads use `accounting.read`; journal creation/update/posting/reversal use `accounting.post`; account, category, and default-chart setup use `accounting.manage`. Additional controls use `accounting.periods.manage`, `accounting.periods.reopen`, `accounting.tax.manage`, `accounting.receivables.manage`, `accounting.payables.manage`, `accounting.bank.manage`, and `accounting.bank.reconcile`. Core tables are created by `0008_accounting`; fiscal periods, tax, and bank controls are created by `0009_accounting_controls`. Rerun `python -m app.db.seed` to add the new permission grants to existing development roles.

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/accounting/account-categories` | List or create tenant account categories. |
| PUT | `/accounting/account-categories/{id}` | Update a category. |
| GET/POST | `/accounting/accounts` | Search/paginate or create ledger accounts. |
| GET | `/accounting/accounts/tree` | Nested chart of accounts. |
| GET/PUT/DELETE | `/accounting/accounts/{id}` | Read, update, or delete an unused non-system account. |
| POST | `/accounting/setup/defaults` | Idempotently install the standard chart of accounts. |
| GET/POST | `/accounting/journal-entries` | List drafts/posted entries or create a balanced journal. |
| GET/PUT | `/accounting/journal-entries/{id}` | Read an entry with lines or update a draft. |
| POST | `/accounting/journal-entries/{id}/post` | Post a draft journal. |
| POST | `/accounting/journal-entries/{id}/reverse` | Create and post a mirrored reversal. |
| GET | `/accounting/summary` | Account, journal, balance, and month-profit overview. |
| GET | `/accounting/trial-balance` | Debit/credit balances with `date_from`, `date_to`, and optional `branch_id`. |
| GET | `/accounting/ledger` | Account movements, opening balance, and closing balance. |
| GET | `/accounting/reports/profit-loss` | Revenue and expense statement for a period. |
| GET | `/accounting/reports/balance-sheet` | Assets, liabilities, equity, and current earnings as of a date. |
| GET/POST | `/accounting/financial-years` | List years with periods or create a fiscal year. |
| PUT | `/accounting/financial-years/{id}` | Update an open fiscal year. |
| POST | `/accounting/financial-years/{id}/close`, `/reopen` | Close a year and its periods, or reopen the year. |
| GET/POST | `/accounting/periods` | List periods or create a non-overlapping posting period. |
| PUT | `/accounting/periods/{id}` | Update an open period. |
| POST | `/accounting/periods/{id}/close`, `/reopen` | Close or reopen a posting period. |
| GET/POST | `/accounting/tax-categories`, `/accounting/tax-rates` | List or create tax configuration. |
| PUT | `/accounting/tax-categories/{id}`, `/accounting/tax-rates/{id}` | Update tax configuration. |
| GET/POST | `/accounting/bank-accounts` | List bank accounts with GL/unreconciled summaries or create one. |
| PUT/DELETE | `/accounting/bank-accounts/{id}` | Update or deactivate a bank account. |
| GET/POST | `/accounting/bank-statement-lines` | List or create statement lines. |
| GET | `/accounting/bank-statement-lines/{id}/candidates` | Matching posted journal candidates. |
| POST | `/accounting/bank-reconciliation/match`, `/unmatch/{id}` | Reconcile or clear a statement match. |
| POST | `/accounting/bank-transfers` | Post a transfer between two bank GL accounts. |
| POST | `/accounting/cash/receipts`, `/accounting/cash/payments` | Post cash/bank receipts and payments. |
| GET | `/accounting/receivables/aging`, `/receivables/customers` | Customer ageing and balance summaries. |
| GET | `/accounting/receivables/customers/{id}/statement` | Customer statement. |
| GET | `/accounting/payables/aging`, `/payables/suppliers` | Supplier ageing and balance summaries. |
| GET | `/accounting/payables/suppliers/{id}/statement` | Supplier statement. |
| GET | `/accounting/reports/cash-bank`, `/cash-flow` | Bank/cash summary and cash-flow statement. |
| GET | `/accounting/reports/tax-summary` | Tax ledger and rate-level sales/purchase tax. |
| GET | `/accounting/reports/journal` | Filtered journal headers, totals, and CSV export. |

Ageing, statements, cash flow, tax summary, and journal report accept `format=csv`. Fiscal period endpoints create and enforce posting windows; closed or locked periods reject posted journals.

Journal bodies accept `entry_date`, optional `branch_id`, `journal_type`, `description`, `reference`, `currency`, `idempotency_key`, `post_immediately`, and at least two `lines` with `account_id`, optional `description`, and exactly one non-zero `debit` or `credit`. Totals must balance. See `BIZFLOW_ACCOUNTING_DOCUMENTATION.md` for the default chart, posting roles, and source-document rules.

The API root is `/api/v1`. Protected CRM requests use a Bearer access token and require `organization_id` as a query parameter. The server verifies active membership and the persisted permission for that organization; a supplied organization ID does not grant access by itself.

## Permissions

Customer operations use `customers.read`, `customers.create`, `customers.update`, `customers.delete`, `customers.import`, and `customers.export`. Supplier operations use the matching `suppliers.*` keys. `DELETE` archives a record; it does not hard-delete business data. Category create uses `*.create`; category edit/delete and related address/contact/note writes use `*.update`.

## Customer endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/customers` | Search, filter, sort, and paginate with `search`, `status`, `category_id`, `include_archived`, `sort`, `order`, `offset`, and `limit`. |
| POST | `/customers` | Create a customer with an automatically generated organization-unique code. |
| GET / PUT / DELETE | `/customers/{customer_id}` | Read, update, or archive a profile. |
| POST | `/customers/{customer_id}/restore` | Restore an archived profile. |
| GET / POST | `/customers/categories` | List or create organization-scoped categories. Category item PUT/DELETE routes manage existing categories; in-use categories cannot be deleted. |
| GET / POST | `/customers/{customer_id}/addresses` | List or add billing, shipping, or other addresses. |
| GET / POST | `/customers/{customer_id}/contacts` | List or add contacts. |
| GET / POST | `/customers/{customer_id}/notes` | List or append internal notes. |
| GET | `/customers/{customer_id}/activity` | Read profile audit activity. |
| POST | `/customers/import` | Import CSV using multipart field `file` (maximum 2 MB). |
| GET | `/customers/export?format=csv` or `format=xlsx` | Export active profiles. |

Individual customers require `full_name`; company customers require `company_name`. Profile fields include email, phones, tax ID, website, category, nonnegative credit limit, currency, payment terms, status, and internal notes.

## Supplier endpoints

Supplier routes mirror the customer routes under `/suppliers`, using the corresponding `suppliers.*` permissions. Supplier fields include company name, primary contact, email, phones, tax ID, website, category, currency, payment terms, status, and notes.

Related address bodies include a two-letter country code and default billing/shipping flags. At most one default of each address type and one primary contact are allowed per profile. Notes are append-only through CRM APIs and record author and creation time.

List responses contain `items`, `total`, `offset`, and `limit`. CSV import returns `imported`, `rejected`, and row-specific errors. Duplicate emails are checked within the organization. Balances, invoices, transactions, and purchase history are not generated until their source modules exist.
# Product, inventory and warehouse APIs (Step 6)

All listed routes are under `/api/v1` and organization-owned routes require an `organization_id` query parameter. They require a bearer access token plus the named permission.

| Route | Permission |
|---|---|
| `GET/POST /products`, `GET/PUT/DELETE /products/{id}` | `products.read/create/update/delete` |
| `POST /products/{id}/restore`, variants, images | `products.update` |
| `GET/POST/PUT/DELETE /product-categories` | read: `products.read`; mutations: `categories.manage` |
| `GET/POST/PUT/DELETE /product-brands` | read: `products.read`; mutations: `brands.manage` |
| `GET/POST /units-of-measure` | `products.read` / `settings.manage` |
| `GET/POST/PUT /warehouses`, warehouse locations | `warehouses.read/create/update` |
| `GET /inventory`, `/inventory/balances`, `/inventory/movements` | `inventory.read` |
| `POST /inventory/receipts`, `/inventory/issues` | `inventory.receive/issue` |
| `POST /inventory/adjustments`, approve action | `inventory.adjust/approve_adjustments` |
| `POST /inventory/adjustments/{id}/reject` | `inventory.approve_adjustments` |
| `GET/POST /inventory/reorder-rules` | `inventory.reports.read/manage` |
| Reservations and release | `inventory.manage` |
| Reorder and valuation reports | `inventory.reports.read` |
| Stock transfer lifecycle | `stock_transfers.read/create/approve/dispatch/receive` |
| Product CSV/XLSX export, CSV import | `products.export/import` |
| Barcode lookup | `products.read` |

Stock-changing request bodies use an idempotency key. The receipt/issue shape is `{ "idempotency_key": "...", "lines": [{"warehouse_id":"...", "product_id":"...", "unit_id":"...", "quantity":"...", "unit_cost":"..."}] }`. Quantities and monetary values are sent as decimal strings. Insufficient available stock returns 409. See `INVENTORY_DOCUMENTATION.md` for transaction and valuation rules.
