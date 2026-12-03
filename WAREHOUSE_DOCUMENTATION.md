# Warehouse management

Warehouses are organization-scoped and can optionally attach to an existing organization branch. Warehouse codes are unique within the organization. Warehouse locations provide optional zone, aisle, rack, shelf and bin fields. Balances and movements can be tracked at warehouse level or at a selected location. A location must belong to the selected warehouse when a stock movement is posted.

Warehouse archival uses its active/archive state; referenced warehouses cannot be deleted because historical ledger and transfer records retain foreign keys. Transfers keep source and destination warehouses and locations so partial delivery is traceable.

## API

- `GET/POST /api/v1/warehouses`
- `GET/PUT /api/v1/warehouses/{warehouse_id}`
- `POST /api/v1/warehouses/{warehouse_id}/locations`
- `GET /api/v1/stock-transfers`
- `POST /api/v1/stock-transfers`
- `GET /api/v1/stock-transfers/{transfer_id}`
- `POST /api/v1/stock-transfers/{transfer_id}/approve`
- `POST /api/v1/stock-transfers/{transfer_id}/dispatch`
- `POST /api/v1/stock-transfers/{transfer_id}/receive`

Warehouse routes are protected by `warehouses.read`, `warehouses.create`, or `warehouses.update`. Transfer operations use the matching `stock_transfers.*` permissions. A stock transfer removes stock from its source on dispatch and adds stock to its destination on each receipt. Partial receipts are supported and a transfer remains partially received until all line quantities arrive.
