# Accounting and finance

The accounting module provides a tenant chart of accounts, double-entry journals, receivables and payables ledgers, tax configuration, fiscal periods, bank reconciliation, cash management, and financial reports. Every record is organization-scoped. Journal and document child rows also carry `organization_id`, and composite foreign keys prevent cross-tenant references.

## Data model and migrations

Revision `0008_accounting` creates the core ledger:

- `account_categories`
- `accounts`
- `accounting_sequences`
- `journal_entries`
- `journal_lines`

Revision `0009_accounting_controls` adds operational controls and reporting support:

- `financial_years` and `accounting_periods` for fiscal close and posting windows.
- `tax_categories` and `tax_rates` for organization-defined tax configuration.
- `bank_accounts` mapping cash/bank records to posting accounts.
- `bank_statement_lines` for statement import and reconciliation.

Apply the chain with `alembic upgrade head`, then rerun `python -m app.db.seed` so existing development system roles receive new permission grants. The seed is idempotent.

## Permissions

| Permission | Grants |
| --- | --- |
| `accounting.read` | Account/category reads, journals, summary, trial balance, ledger, profit & loss, balance sheet, cash flow, tax summary, journal report. |
| `accounting.post` | Create/update journals, post drafts, and reverse posted entries. |
| `accounting.manage` | Create/update/delete accounts, manage categories, and install the default chart. |
| `accounting.receivables.manage` | Customer ageing, customer balances, and customer statements. |
| `accounting.payables.manage` | Supplier ageing, supplier balances, and supplier statements. |
| `accounting.bank.manage` | Bank account setup, statement lines, transfers, cash receipts, and cash payments. |
| `accounting.bank.reconcile` | View reconciliation candidates, match statement lines, and unmatch. |
| `accounting.periods.manage` | Create/update financial years and periods, close years, and close periods. |
| `accounting.periods.reopen` | Reopen financial years and closed periods. |
| `accounting.tax.manage` | Create/update tax categories and tax rates. |

FastAPI enforces every permission. Frontend route guards and sidebar entries mirror the same keys but are not the security boundary.

## Setup

1. Apply migrations with `alembic upgrade head`.
2. Rerun `python -m app.db.seed`.
3. Install the default chart with `POST /api/v1/accounting/setup/defaults` or the accounting dashboard button.

Default-chart installation is idempotent: existing category/account codes are preserved and missing records are added. Accounts are mapped to system roles used by automatic source-document posting.

## Default chart and system roles

| Code | Account | Role |
| --- | --- | --- |
| 1110 | Cash on Hand | `cash` |
| 1120 | Bank Accounts | `bank` |
| 1130 | Accounts Receivable | `accounts_receivable` |
| 1140 | Inventory | `inventory` |
| 1150 | Tax Receivable | `tax_receivable` |
| 2110 | Accounts Payable | `accounts_payable` |
| 2120 | Tax Payable | `tax_payable` |
| 3110 | Retained Earnings | `retained_earnings` |
| 3190 | Opening Balance Equity | `opening_balance_equity` |
| 4100 | Sales Revenue | `sales_revenue` |
| 5100 | Cost of Goods Sold | `cost_of_goods_sold` |
| 5200 | Purchases | `purchases` |
| 5300 | General & Administrative Expenses | `general_expense` |

Parent accounts (`1000`, `1100`, `2000`, etc.) are headers and stop allowing posting when a child is added. A system role is unique per organization and must belong to an active, posting-enabled account. System accounts cannot be deleted; deactivate them instead.

## Journal rules

- A journal entry requires at least two lines.
- Each line contains exactly one non-zero debit or credit; amounts are rounded to cents.
- Total debits must equal total credits before a number is assigned.
- Posting accounts must belong to the tenant, be active, allow posting, and must not be parents.
- Journal numbers use an organization/branch sequence (`JE-000001`) guarded by an organization row lock.
- Only draft entries can be edited or posted. Posted entries are immutable; corrections use reversal.
- Reversal creates a mirrored posted entry, links it to the original, and marks the original `reversed`. Reports include both, so the net effect is zero.
- Entry statuses are `draft`, `posted`, `reversed`, and `cancelled`.
- Journal types include `manual`, `sales_invoice`, `customer_payment`, `supplier_bill`, `supplier_payment`, `bank_transfer`, `cash_receipt`, `cash_payment`, `reversal`, `opening`, and `adjustment`.

## Automatic source-document posting

When the required role-mapped accounts exist, the source modules post journals in the same database transaction:

| Source event | Debit | Credit |
| --- | --- | --- |
| Sales invoice issued | Accounts Receivable (grand total) | Sales Revenue (net) + Tax Payable (tax) |
| Customer payment recorded | Cash or Bank | Accounts Receivable |
| Supplier bill posted | Purchases (net) + Tax Receivable (tax) | Accounts Payable (grand total) |
| Supplier payment recorded | Accounts Payable (allocated amount) | Cash or Bank |

Posting is idempotent by `source_type`, `source_id`, and `journal_type`; duplicate requests do not create a second entry. If the chart is not configured or a required account is missing, automatic posting is skipped and the sales/purchasing transaction still completes. Tax lines are only posted for non-zero tax; a missing tax account skips the automatic entry rather than posting an unbalanced journal.

Cash payments use the `cash` role; all other methods use `bank` with a fallback to `cash`.

## Fiscal periods

Financial years group one or more accounting periods. Periods have `open`, `closed`, or `locked` status.

- When no periods exist for an organization, posting remains unrestricted for backward compatibility.
- Once periods exist, every posted journal must fall inside exactly one period.
- Closed and locked periods reject new postings and post-immediately journal creation.
- Periods cannot overlap and must fall inside their financial year.
- Closing a financial year closes its open periods. Reopening a year does not automatically reopen periods.
- Reopening a period requires its financial year to be open first.

Draft entries can be created for any date; period enforcement occurs when posting.

## Tax configuration

Tax categories group tax rates for reporting. Rates store a percentage (`0`–`100`), optional jurisdiction, and an inclusive-default flag. They are organization-configured values; no jurisdiction-specific rates are hardcoded.

The tax summary reports:

- Tax collected and paid from accounts with `tax_payable` and `tax_receivable` roles.
- Net tax position.
- Sales tax grouped by invoice-item rate.
- Purchase tax grouped by supplier-bill-item rate.

Source documents continue to store their own tax rate and tax amount snapshots. Tax configuration is used for setup and analysis; it does not rewrite historical documents.

## Receivables and payables

Receivable ageing uses issued, partially paid, and overdue customer invoices. Payable ageing uses posted, partially paid, and overdue supplier bills. Buckets are `current`, `1-30`, `31-60`, `61-90`, and `90+`.

- Outstanding receivables subtract active payment allocations, direct refunds, and issued credit notes.
- Outstanding payables subtract the bill's paid amount.
- Customer and supplier statements list source documents, payments, and credits in date order with a running balance.
- Ageing and statement endpoints support CSV export.

## Cash, bank, and reconciliation

A bank account maps a logical cash/bank record to an active asset posting account and optionally a branch. Opening balances are stored on the bank record for reporting; they are not silently posted as journals.

- Bank statement lines store signed amounts. Positive amounts represent deposits; negative amounts represent withdrawals.
- Transfers create a posted journal between the source and destination bank GL accounts.
- Cash receipts debit the selected cash/bank account and credit a counter account.
- Cash payments debit a counter account and credit the selected cash/bank account.
- Statement-line external IDs are unique per organization and bank account when provided.
- Reconciliation candidates are posted journal entries touching the bank GL account with the same cash movement and a statement date within ±14 days.
- A statement line can match only one journal entry; a journal entry cannot be reconciled to multiple statement lines.
- Unmatching clears the match but leaves both the journal and statement line intact.

## Reports

Reports are built from journal lines on entries in `posted` or `reversed` status. Draft and cancelled entries never affect balances.

- **Trial balance** — net debit/credit balance per account. Opening balances are included when no `date_from` is supplied and the opening date is on or before `date_to`.
- **General ledger** — opening balance, per-journal movement, running balance, and closing balance for one account.
- **Profit & loss** — revenue less expenses for a period, using credit-minus-debit for revenue and debit-minus-credit for expenses.
- **Balance sheet** — asset, liability, and equity balances as of a date; current-period earnings are added to equity. The response includes a `balanced` flag.
- **Cash flow** — opening cash, operating/investing/financing sections, net change, and closing cash derived from cash and bank accounts.
- **Tax summary** — tax ledger movements plus rate-level sales and purchase tax.
- **Journal report** — filtered journal headers, totals, and per-type summary.

Trial balance, ledger, profit & loss, balance sheet, receivable ageing, payable ageing, customer statements, supplier statements, cash flow, tax summary, and journal report support CSV export with `format=csv`.

## API

All routes are under `/api/v1` and require `organization_id` unless noted. Branch-scoped users are limited to their branch.

| Method | Path |
| --- | --- |
| GET/POST | `/accounting/account-categories` |
| PUT | `/accounting/account-categories/{id}` |
| GET/POST | `/accounting/accounts` |
| GET | `/accounting/accounts/tree` |
| GET/PUT/DELETE | `/accounting/accounts/{id}` |
| POST | `/accounting/setup/defaults` |
| GET/POST | `/accounting/journal-entries` |
| GET/PUT | `/accounting/journal-entries/{id}` |
| POST | `/accounting/journal-entries/{id}/post` |
| POST | `/accounting/journal-entries/{id}/reverse` |
| GET | `/accounting/summary` |
| GET | `/accounting/trial-balance` |
| GET | `/accounting/ledger` |
| GET | `/accounting/reports/profit-loss` |
| GET | `/accounting/reports/balance-sheet` |
| GET/POST | `/accounting/financial-years` |
| PUT | `/accounting/financial-years/{id}` |
| POST | `/accounting/financial-years/{id}/close`, `/reopen` |
| GET/POST | `/accounting/periods` |
| PUT | `/accounting/periods/{id}` |
| POST | `/accounting/periods/{id}/close`, `/reopen` |
| GET/POST | `/accounting/tax-categories` |
| PUT | `/accounting/tax-categories/{id}` |
| GET/POST | `/accounting/tax-rates` |
| PUT | `/accounting/tax-rates/{id}` |
| GET/POST | `/accounting/bank-accounts` |
| PUT/DELETE | `/accounting/bank-accounts/{id}` |
| GET/POST | `/accounting/bank-statement-lines` |
| GET | `/accounting/bank-statement-lines/{id}/candidates` |
| POST | `/accounting/bank-reconciliation/match` |
| POST | `/accounting/bank-reconciliation/unmatch/{id}` |
| POST | `/accounting/bank-transfers` |
| POST | `/accounting/cash/receipts`, `/cash/payments` |
| GET | `/accounting/receivables/aging` |
| GET | `/accounting/receivables/customers` |
| GET | `/accounting/receivables/customers/{id}/statement` |
| GET | `/accounting/payables/aging` |
| GET | `/accounting/payables/suppliers` |
| GET | `/accounting/payables/suppliers/{id}/statement` |
| GET | `/accounting/reports/cash-bank` |
| GET | `/accounting/reports/cash-flow` |
| GET | `/accounting/reports/tax-summary` |
| GET | `/accounting/reports/journal` |

Journal bodies accept `entry_date`, optional `branch_id`, `journal_type`, `description`, `reference`, `currency`, `idempotency_key`, `post_immediately`, and at least two `lines` with `account_id`, optional `description`, and exactly one non-zero `debit` or `credit`. Totals must balance.

## Frontend

| Route | Screen |
| --- | --- |
| `/app/accounting` | Overview, summary cards, and default-chart setup. |
| `/app/accounting/accounts` | Searchable chart of accounts with edit/delete actions. |
| `/app/accounting/accounts/new`, `/accounts/{id}/edit` | Account form. |
| `/app/accounting/categories` | Category list and creation. |
| `/app/accounting/journals` | Journal list with status filter. |
| `/app/accounting/journals/new` | Multi-line balanced journal form. |
| `/app/accounting/journals/{id}` | Journal detail with post/reverse actions. |
| `/app/accounting/reports` | Report index. |
| `/app/accounting/trial-balance`, `/ledger`, `/profit-loss`, `/balance-sheet` | Financial statements. |
| `/app/accounting/receivables`, `/payables` | Ageing, balances, statements, and CSV export. |
| `/app/accounting/cash-bank` | Bank accounts, transfers, cash receipts/payments, and balances. |
| `/app/accounting/reconciliation` | Statement-line entry, candidates, match, and unmatch. |
| `/app/accounting/tax`, `/tax-summary` | Tax configuration and tax reporting. |
| `/app/accounting/periods` | Financial years, periods, close, and reopen. |
| `/app/accounting/cash-flow`, `/journal-report` | Cash flow and journal reports with CSV export. |

Navigation and routes check persisted permissions, but FastAPI remains the enforcement point.

## Testing

Backend tests use disposable PostgreSQL schemas. Run:

```bash
cd backend
source .venv/bin/activate
python -m pytest -q
```

When PostgreSQL is unavailable, database integration tests skip with a clear message. Frontend checks:

```bash
cd frontend
npx tsc --noEmit -p tsconfig.app.json
npm run build
npm test -- --run
```

## Current limitations

- Credit notes, sales returns/refunds, purchase returns, inventory receipts/issues, and stock valuation are not automatically posted to the ledger yet.
- Cancelling an already-issued invoice or posted supplier bill does not automatically reverse its journal; use a manual reversing journal until source-linked reversals are implemented.
- Cost of goods sold is not derived from inventory movements.
- Bank statement import is manual; there is no file parser or bank-feed integration.
- Reconciliation matches whole statement lines to journal entries by amount and date window; split or partial matching is not supported.
- Tax configuration and tax reports do not generate jurisdiction-specific tax returns or filings.
- Multi-currency translation, budgets, and consolidated group reporting are not implemented.
- Payments post the full cash movement; customer overpayments are credited to receivables rather than a separate customer-advances liability account.
- Supplier payment journals post the allocated amount; unallocated supplier payment amounts and prepayments are not represented in the ledger.
- Existing source documents are not backfilled if the chart is installed after they were issued; only new postings are recorded automatically.
- The chart of accounts is per organization; branch reporting uses journal `branch_id` for trial balance and statements but accounts are shared.
