# Inventory and stock control

## Ledger and balances

Every posted stock change is an append-only `stock_movements` row. A PostgreSQL trigger prevents updating or deleting a movement; corrections must be represented by compensating movements. `stock_balances` is a transactionally maintained projection. The service serializes stock operations by locking the tenant row, then locks the relevant balance, including when a balance is being created. A unique organization/idempotency key prevents a client retry from posting an operation twice. Issues and reservations fail when they would make available stock negative. The database also constrains on-hand and reserved quantities to non-negative values with reserved no greater than on-hand.

Stock quantities are converted only between units with the same configured dimension. The original entered quantity and unit remain on each movement; `base_quantity` records the product-unit normalized amount used for balances. For example, a product measured in kilograms may receive a gram quantity if the organization configured gram with the same `mass` dimension and a correct `factor_to_base`. Conversion factors are organization-specific configuration and should reflect actual pack sizes. The seed script only adds unambiguous development units.

## Cost valuation

The initial costing method is perpetual weighted average per organization, warehouse, product/variant and optional location balance. A receipt recalculates average cost as `(existing quantity × existing average cost + received quantity × receipt unit cost) / resulting quantity`. Issues and adjustments out use the current average cost. Transfers carry the source average cost to the destination and do not change total organization quantity or value; stock in transit is excluded from the on-hand valuation report. This is an inventory valuation foundation, not an accounting ledger. No currency conversion or multi-currency valuation is performed.

An adjustment records the count and the system quantity observed when it is created. Approval takes the tenant inventory lock and posts the difference against the then-current balance, so intervening receipts/issues do not cause the balance to be set directly. The current API supports pending and approved/posting states; a separate rejection workflow and configurable multi-step approvals remain future work.

## Operations

1. Create a product unit, product, and warehouse.
2. Post `/api/v1/inventory/receipts` with a unique idempotency key. Include a receipt `unit_cost` for weighted-average valuation.
3. Inspect `/api/v1/inventory/balances` and `/api/v1/inventory/movements`.
4. Post `/api/v1/inventory/issues`; an issue beyond available stock returns HTTP 409.
5. For counts, create `/api/v1/inventory/adjustments` and approve it with the adjustment approval permission.
6. Create a transfer, approve it, dispatch it, and submit one or more receipts. Source and destination movements preserve the ledger trail.

The development seed adds permissions, default roles and a demo organization’s unambiguous unit records. It does not create product or stock demo data.

## Inventory APIs

- `GET /api/v1/inventory` and `GET /api/v1/inventory/balances`
- `GET /api/v1/inventory/movements`
- `POST /api/v1/inventory/receipts` and `POST /api/v1/inventory/issues`
- `POST /api/v1/inventory/adjustments` and `POST /api/v1/inventory/adjustments/{id}/approve`
- `POST /api/v1/inventory/reservations` and `POST /api/v1/inventory/reservations/{id}/release`
- `GET /api/v1/inventory/reorder-report`
- `GET /api/v1/inventory/valuation`
- `GET/POST /api/v1/stock-transfers` and transfer approve, dispatch, receive actions

Every operation requires an organization scope and backend permission. All product, variant, warehouse, location and unit lookups are constrained to that organization.

## Current boundaries

The current UI provides product catalog, catalog taxonomy, warehouse listing/creation, a real stock overview, stock receipt/issue entry, movement listing, count adjustment submission/approval, and transfer draft/approve/dispatch/partial receipt workflows. Reservation administration, barcode label printing and product image storage remain API/data-model or future-integration work. Inventory routes currently require organization-wide role permissions; branch-scoped inventory access is denied until warehouse branch filtering is added consistently to every read/write operation.
