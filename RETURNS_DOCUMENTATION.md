# Sales returns, credit notes and refunds

Create a return against an issued invoice with invoice item UUIDs, quantities, reason, condition, and optional sellable restock quantity/warehouse. Earlier non-rejected returns count against the invoiced quantity. Approval issues a credit note for the validated amount. Receipt posts sellable units through the inventory movement service only after approval; damaged/non-resalable quantity is not added to stock. Restocking requires original fulfillment cost history.

The refund action returns previously paid amounts up to eligible allocations. If the invoice was unpaid, the credit stays on the customer account and no cash refund is recorded. Corrections use compensating records rather than rewriting stock history.

API lifecycle: `POST /api/v1/sales-returns` → `/approve` → `/receive` → `/refund`. Rejected returns do not consume the invoice item return quantity. Each operation requires its matching `sales_returns.*` permission.
