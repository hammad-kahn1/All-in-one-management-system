# Customer invoicing

Invoices may be drafted directly or created from a confirmed sales order. Each invoice stores customer and organization details, dates, terms, currency, tax/discount totals, and line snapshots. Issued invoices are treated as finalized; corrections use an eligible cancellation or a credit note. `GET /api/v1/invoices/{invoice_id}/pdf` returns a print-friendly A4 PDF.

Statuses are draft, issued, partially paid, paid, overdue, cancelled, and credited. Invoice paid, credited, and outstanding amounts are calculated from active payment allocations, issued credit notes, and recorded refunds. A payment row by itself never marks an invoice paid.

All calculations use Python `Decimal` and cent rounding; PostgreSQL stores values as `NUMERIC(18,6)`. Percentage and fixed discounts are validated server-side. Tax-exclusive lines add calculated tax. Tax-inclusive lines extract the tax component before applying order discounts. Product price/tax changes do not rewrite document snapshots.

The initial PDF includes organization/customer snapshots, line items, dates, subtotal, discounts, tax, grand total, paid/outstanding amounts, terms, payment instructions, and a signature line. Logo rendering and PDF email attachments are not implemented yet.
