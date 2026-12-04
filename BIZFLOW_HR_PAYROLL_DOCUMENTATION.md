# BizFlow HR and Payroll

## Architecture

HR records are organization scoped and reference the existing organization, branch, user, and accounting tables. The employee's optional `user_id` links an employee record to an authenticated account; it does not create an account or grant access. Salary structures, attendance, leave, payroll runs, payroll lines, employee loans, and employee history have separate tables. `EmployeeHistory` and the shared `AuditLog` record key employee and payroll changes.

## Employee workflows

Users with `employees.manage` can register employees and change employment status to active, suspended, resigned, or terminated. Employee numbers are generated when omitted. Status transitions record employee history and audit events. Department records support a budget and organization-wide code. Branch and department references are validated by tenant-composite foreign keys.

## Attendance rules

Attendance is entered explicitly; the system does not synthesize missing days. One attendance record per employee and date is enforced. Worked hours are calculated from provided timestamps. Overtime currently uses a configurable-in-code eight hour daily threshold and should be treated as an initial operational rule. Corrections should be handled by an authorized manager editing the attendance record; a dedicated request and approval workflow is not yet exposed.

## Leave policies

Leave types and annual allowance are configured per organization. Applications remain pending until an authorized reviewer approves or rejects them. Approval checks the configured allowance against approved requests. Working-day calendars, accrual schedules, carry-over, partial-day rules, and location-specific holidays are not currently modeled; the submitted day count is explicit input.

## Payroll calculations

Every salary amount uses `Decimal` backed by `NUMERIC`. Gross pay is basic salary plus configured allowances. Deductions are the configured salary deductions plus approved loan installments. Net pay is gross pay minus deductions; negative results are rejected. Taxes and employer contributions are stored as configured salary components, but no jurisdiction rules or automatic tax calculations are applied. Payroll periods are unique per organization, and each employee appears once per run.

Payroll follows draft, approved, and finalized states. Finalization requires approval, creates a posted journal entry in the same database transaction, freezes the run through API state checks, and applies loan repayments once. A failed posting rolls back the payroll finalization. Configure posting accounts with system roles `payroll_expense`, `payroll_payable`, and, when deductions exist, `payroll_deductions_payable`. Finalized runs are not edited in place; reversals and adjustments require a future dedicated workflow.

## Accounting integration

The payroll expense is debited for gross pay. Net pay is credited to salary payable and deductions are credited to deductions payable. The journal uses source type `payroll_run` and a run-based idempotency key. Account roles are organization-specific. Payroll posting respects open accounting periods and branch scope through the accounting service.

## Permissions and data isolation

All administrative routes use backend `require_permission` checks. Employee, branch, department, loan, attendance, leave, and payroll queries are constrained to the authorized organization. Branch-scoped operators are limited to their branch. Salary structures and payroll endpoints use separate HR and payroll permissions. The self-service endpoint finds only an employee linked to the authenticated user and returns that employee's own attendance, leave, and finalized payslip lines.

Seed permissions include employee/department management, attendance, leave, salary, payroll approval, loan management, and self-service. The default HR Manager role receives administrative HR permissions. Grant `hr.self_service` separately to employee accounts.

## Migrations

Revision `0010_hr_payroll` adds HR tables after accounting controls. It creates only the HR table metadata and its downgrade drops only those tables. It does not modify or delete existing business records.

## Testing

Run backend checks from `backend` with `pytest`. PostgreSQL integration tests use the disposable isolated-schema fixture and `TEST_DATABASE_URL` when provided; they do not drop or rewrite application tables. Frontend checks use `npm test` and `npm run build` from `frontend`.

## Known limitations

The initial module does not yet have file upload storage, a full employee edit form, time-zone based late/early calculations, attendance correction approval requests, accrual calendars, custom job-position entities, salary history, payroll payment recording, payroll reversal UI, payslip PDF generation, comprehensive HR analytics, or fully featured report filters. Employee document fields store metadata references only. Leave balances are allowance minus approved usage rather than a ledger of accrual transactions. Configure accounting system roles before payroll finalization.
