# Sales and order workflows

Step 7 adds tenant-scoped quotations, sales orders, fulfillment, customer invoicing, payment allocation, credit notes, sales returns, refunds and customer statements. All endpoints require a signed-in user, active organization membership, an `organization_id` query parameter, and the relevant server-side permission. Branch filters are checked against the user's branch scope.

## Quotation to fulfillment

1. Create a draft quotation with customer and product lines. The API reads current product/variant prices and tax rates, calculates discounts, and stores item/customer snapshots.
2. Duplicate through the idempotent duplicate endpoint, print using the quotation PDF endpoint, or send through configured SMTP. Without SMTP configuration the API returns an error instead of claiming a message was sent.
3. Accept or reject a sent quotation. Expired quotations cannot be accepted.
4. Convert an accepted quotation into a draft order, or create a direct draft order.
5. Confirm an order. Each line reserves stock through `app.services.inventory.post_movement`; reservation records and balance changes share the database transaction.
6. Fulfill quantities from reservations. Fulfillment appends stock issue movements and reduces reservations together. Partial fulfillment is supported and over-fulfillment is rejected.
7. Cancel a draft or confirmed/partially fulfilled order. Unused reservations are released with ledger movements. Issued stock is not silently restored.

Critical operations use organization-scoped idempotency keys. Number sequences serialize against the organization row and are unique by organization/document type, optionally branch-specific. Numbers are not reused after cancellation.

## Financial behavior

The backend computes all totals with `Decimal`; clients cannot submit trusted totals. Product prices, names, SKUs, unit labels, tax rates, and customer details are captured as transaction snapshots. Sales summary values derive only from stored confirmed orders, issued invoices, active allocations, refunds, and sent quotations. Customer statements begin at zero only because no opening-balance feature is configured; the response names this source explicitly.

## Current scope notes

- Quotation and invoice PDFs are application-generated print-friendly A4 PDFs. SMTP sends a message with a workspace reference; attaching a generated PDF is not yet implemented.
- Initial sales screens connect to the API and support basic create/list/review and send, confirm, issue, and PDF actions. Advanced multi-line editing, quote duplication, approval queues, payment-allocation UI, rich report filters, and full statement navigation remain follow-up UI work.
- Customer-specific price lists, configured tax catalogs, payment-terms automation, and branch-specific email branding remain future foundations.
- Direct invoices can be created; returned items from a direct invoice cannot be restocked because there is no fulfillment cost history.
- General-ledger posting, card processing, and purchasing are outside Step 7.
