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
