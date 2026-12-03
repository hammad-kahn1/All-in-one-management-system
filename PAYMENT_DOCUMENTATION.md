# Customer payments and allocations

Supported recorded methods are cash, bank transfer, card, cheque, and other. BizFlow does not accept or store raw card data. One payment can be allocated across multiple invoices for the same organization, customer, and currency; each invoice can receive multiple payments. Active allocations determine paid balances. Allocation requests are idempotent and reject duplicate invoice IDs, over-allocation, mismatched customers/currencies, and cross-tenant invoices.

Reversal marks allocations reversed and recalculates invoice state. Refund records reference a payment and invoice and enforce the remaining refundable allocation. Refund recording is bookkeeping only; actual bank/card movement remains external. Statements show invoices as debits, allocations and credit notes as credits, and cash refunds as debits. An opening balance is not invented.

Workflow: `POST /api/v1/payments`, then `POST /api/v1/payments/{payment_id}/allocate` with an idempotency key and invoice/amount pairs. Review with `GET /api/v1/payments/{payment_id}`. Reverse through `/reverse` only when no refund exists; record eligible refunds through `/refund`.
