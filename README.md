# BizFlow ERP

Starter workspace for the BizFlow ERP React frontend and FastAPI backend, with a PostgreSQL database foundation.

## macOS prerequisites

Install Homebrew if needed, then install Node.js, Python, and Docker Desktop:

```bash
brew install node python@3.13
```

Install and start Docker Desktop, then verify the tools:

```bash
node --version
npm --version
python3.13 --version
docker --version
docker compose version
```

Docker Desktop must be running before using Compose. PostgreSQL is provided by the Compose service; a host PostgreSQL installation is not required.

## Configure local environment

Run from the project root:

```bash
test -f .env || cp .env.example .env
```

The example contains development-only values. `DATABASE_URL` may be left blank; the backend derives an async PostgreSQL URL from `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT`. Change the local password in `.env` before using the database beyond a private development machine. `.env` is ignored by Git.

## Start local services

```bash
docker compose up -d postgres redis mailpit
docker compose ps
```

Wait for `postgres` and `redis` to report `healthy`. PostgreSQL uses the named `bizflow_postgres_data` volume. Mailpit accepts local development mail on port 1025 and shows messages at <http://127.0.0.1:8025>. To stop services while preserving the database, run `docker compose stop`. Do not use `docker compose down -v` unless you intend to permanently remove the database volume.

## Install Python dependencies and initialize the database

From the project root:

```bash
python3.13 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements-dev.txt
cd backend
alembic upgrade head
python -m app.db.seed
```

The seed creates one demo organization, one branch, the system permission catalog, and default roles. It does not create a user or password. Rerun it after upgrades that add permissions so existing development roles receive the new permission keys.

## Start the applications

In one terminal, from the project root:

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite normally serves at <http://localhost:5173>. FastAPI docs are at <http://127.0.0.1:8000/docs>.

## Authentication setup

Open <http://localhost:5173/register> to create an owner account, organization, first branch, and default roles. Open the verification message in Mailpit at <http://127.0.0.1:8025>, then use the link to activate the account. Access tokens stay in frontend memory; refresh tokens use HttpOnly cookies. Use `localhost` consistently for the frontend and API so development cookies behave as expected.

For production, set a random `JWT_SECRET_KEY` of at least 32 characters, use HTTPS (`AUTH_COOKIE_SECURE=true`), configure Redis and a real SMTP service, and set `FRONTEND_ORIGINS` to the exact trusted frontend origins. Do not deploy the development `.env.example` values.

## Checks

From the project root:

```bash
(cd frontend && npm run build)
(cd frontend && npm test)
(cd backend && source .venv/bin/activate && python -m compileall -q app alembic tests)
(cd backend && source .venv/bin/activate && pytest -q)
```

Database integration tests use PostgreSQL and create a uniquely named temporary schema for each test. They drop only that schema. Set `TEST_DATABASE_URL` to a dedicated PostgreSQL test database when you do not want tests to connect to the development database. SQLite is not used as a substitute.

## ERP workspace and administration

After verifying your account and signing in, open <http://localhost:5173/app>. The dashboard uses organization, branch, customer, and audit data from the API. Sales overview metrics use the Step 7 sales API. Accounting is available at `/app/accounting`; HR is available at `/app/hr` for authorized users.

The current administration pages are:

- `/app/users` — organization members, invitations, role/branch assignments, membership status, and activity.
- `/app/roles` — custom role management and permission assignment; system roles are protected.
- `/app/branches` — organization branch administration.
- `/app/organization` — organization profile and preferences. Logo configuration currently accepts a URL; file upload storage is not configured.
- `/app/audit` — searchable, paginated, read-only audit history.
- `/app/customers` — customer profiles, categories, contacts, addresses, notes, archive/restore, CSV import, and CSV/XLSX export.
- `/app/suppliers` — supplier profiles, categories, contacts, addresses, notes, archive/restore, CSV import, and CSV/XLSX export.
- `/app/products` — organization product catalog, variants through the API, categories/brands, CSV import/export, and barcode lookup.
- `/app/warehouses` — warehouse listing and setup.
- `/app/inventory` — real stock balance and valuation overview.
- `/app/inventory/operations` — stock receipt and issue entry with request idempotency.
- `/app/inventory/movements` — recent immutable stock ledger entries.
- `/app/inventory/workflows` — stock count adjustments and warehouse transfer lifecycle.
- `/app/accounting` — finance overview, chart of accounts, categories, journals, trial balance, ledger, profit & loss, balance sheet, receivables/payables ageing, cash & bank, reconciliation, tax, fiscal periods, cash flow, and journal reporting.
- `/app/hr` — employee directory, departments, attendance, leave, payroll, loans, and employee self-service views.

Inventory APIs also provide stock adjustments and approval, reservation/release, reorder and valuation reports, and transfer draft/approve/dispatch/partial receipt actions. These API workflows are documented in `INVENTORY_DOCUMENTATION.md`; dedicated frontend screens for all of them are still pending.

## Sales, invoicing and payments

The Step 7 sales workspace is available at `/app/sales`. It provides a database-backed sales overview and screens for quotations, sales orders, invoices, payments, and returns. It uses the configured inventory movement service for sales-order reservations, fulfillment issues, cancellation releases, and approved return restocking. Monetary calculations and document numbers are server-owned.

Before exercising the sales workflow, apply the new revision and refresh seeded permission grants:

```bash
cd backend
alembic upgrade head
python -m app.db.seed
```

Create a customer and product in the workspace first. Create/send/accept a quotation, convert it to a draft sales order, confirm it to reserve available stock, fulfill it, create an invoice from the confirmed order using `POST /api/v1/invoices` with `sales_order_id`, issue the invoice, record a payment, and allocate it against the invoice. Invoice PDF and customer statement exports are available from their API endpoints. Detailed rules and currently unsupported interface actions are listed in `SALES_DOCUMENTATION.md`, `INVOICING_DOCUMENTATION.md`, `PAYMENT_DOCUMENTATION.md`, and `RETURNS_DOCUMENTATION.md`.

To set up the Step 6 schema and demo organization-scoped unit records, start PostgreSQL, run `cd backend && source .venv/bin/activate && alembic upgrade head`, then `python -m app.db.seed`. Development seed does not create users, products, or stock quantities.

## Accounting and finance

Step 9 adds a double-entry accounting workspace at `/app/accounting`. Run the latest migrations and rerun the seed so existing development roles receive the new `accounting.manage` grant:

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
python -m app.db.seed
```

Install the default chart of accounts from the accounting dashboard (or `POST /api/v1/accounting/setup/defaults`). Once role-mapped accounts exist, issuing an invoice or posting a supplier bill records a balanced journal automatically; customer and supplier payments post their cash/bank and receivable/payable legs. Source documents remain fully usable when accounting is not configured because automatic posting is skipped when required accounts are missing.

The workspace includes the chart of accounts and categories, journal entry creation/posting/reversal, the trial balance, general ledger, profit & loss, balance sheet, customer/supplier ageing and statements, tax configuration and summaries, fiscal years and periods, bank accounts and reconciliation, cash receipts/payments/transfers, cash flow, and journal reports. Accounting APIs require `accounting.read` for ledger/report reads, `accounting.post` for journal writes and reversals, and `accounting.manage` for account, category, and default-chart changes. Controls add granular permissions for receivables, payables, bank, reconciliation, tax, and period close/reopen. See `BIZFLOW_ACCOUNTING_DOCUMENTATION.md` for posting rules, account roles, reporting, and current limitations.

The API applies organization membership and role/permission checks on every administration request. Branch selection is checked against the signed-in user's branch assignments. UI preferences store only workspace IDs, theme, and sidebar state in browser storage; access and refresh tokens are not stored there.

For database design, tenant constraints, and migration details, see [DATABASE.md](DATABASE.md) and [ARCHITECTURE.md](ARCHITECTURE.md). CRM routes and permissions are listed in [API_DOCUMENTATION.md](API_DOCUMENTATION.md).
