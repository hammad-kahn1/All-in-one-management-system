"""Accounting and finance APIs: chart of accounts, journals, ledgers, and reports."""

import csv
import io
import uuid
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantAuthorizationContext, require_permission
from app.core.database import get_session
from app.models import (
    Account, AccountCategory, AccountingPeriod, BankAccount, BankStatementLine,
    FinancialYear, JournalEntry, JournalLine, Organization, TaxCategory, TaxRate,
)
from app.schemas.accounting import (
    AccountCategoryInput, AccountCategoryUpdate, AccountInput, AccountUpdate,
    AccountingPeriodInput, AccountingPeriodUpdate, BankAccountInput, BankAccountUpdate,
    BankStatementLineInput, BankTransferInput, CashTransactionInput, FinancialYearInput,
    FinancialYearUpdate, JournalEntryInput, JournalEntryUpdate, ReconciliationMatchInput,
    TaxCategoryInput, TaxCategoryUpdate, TaxRateInput, TaxRateUpdate,
)
from app.services.accounting import (
    _validate_posting_accounts, accounting_summary, balance_sheet, bank_summary,
    cash_flow, create_journal_entry, customer_statement, financial_year_options,
    get_account, journal_report, ledger, money, normal_balance_for, payable_aging,
    post_journal_entry, profit_and_loss, receivable_aging, reconciliation_candidates,
    reverse_journal_entry, seed_default_chart, supplier_statement, tax_summary,
    trial_balance, match_statement_line,
)
from app.services.audit import add_audit_event

router = APIRouter(tags=["accounting and finance"])


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Conflicting account code, category, or journal reference") from exc


def _branch_scope(tenant: TenantAuthorizationContext, branch_id: UUID | None) -> None:
    if tenant.branch_id is not None and branch_id is not None and tenant.branch_id != branch_id:
        raise HTTPException(403, "This record is outside your branch scope")


def _entry_detail(entry: JournalEntry, lines: list[JournalLine], accounts: dict[UUID, Account]) -> dict:
    return {
        "entry": entry,
        "lines": [
            {
                "id": line.id,
                "account_id": line.account_id,
                "account_code": accounts[line.account_id].code if line.account_id in accounts else None,
                "account_name": accounts[line.account_id].name if line.account_id in accounts else None,
                "description": line.description,
                "debit": line.debit,
                "credit": line.credit,
                "line_number": line.line_number,
            }
            for line in lines
        ],
    }


async def _load_entry(session: AsyncSession, tenant: TenantAuthorizationContext, entry_id: UUID, *, lock: bool = False) -> dict:
    stmt = select(JournalEntry).where(
        JournalEntry.id == entry_id, JournalEntry.organization_id == tenant.organization_id
    )
    if lock:
        stmt = stmt.with_for_update()
    entry = await session.scalar(stmt)
    if entry is None:
        raise HTTPException(404, "Journal entry not found")
    _branch_scope(tenant, entry.branch_id)
    lines = list(
        (
            await session.scalars(
                select(JournalLine)
                .where(JournalLine.journal_entry_id == entry.id)
                .order_by(JournalLine.line_number)
            )
        ).all()
    )
    accounts = {
        row.id: row
        for row in (
            await session.scalars(
                select(Account).where(
                    Account.organization_id == tenant.organization_id,
                    Account.id.in_({line.account_id for line in lines}),
                )
            )
        ).all()
    }
    return _entry_detail(entry, lines, accounts)


async def _validate_scope_targets(
    session: AsyncSession, organization_id: UUID, *, category_id: UUID | None, parent_id: UUID | None,
    exclude_id: UUID | None = None,
) -> None:
    if category_id is not None:
        exists = await session.scalar(
            select(AccountCategory.id).where(
                AccountCategory.id == category_id, AccountCategory.organization_id == organization_id
            )
        )
        if exists is None:
            raise HTTPException(422, "Account category is invalid for this organization")
    if parent_id is not None:
        parent = await session.scalar(
            select(Account).where(Account.id == parent_id, Account.organization_id == organization_id)
        )
        if parent is None:
            raise HTTPException(422, "Parent account is invalid for this organization")
        if exclude_id is not None and parent.id == exclude_id:
            raise HTTPException(422, "An account cannot be its own parent")
        cursor = parent
        seen: set[UUID] = set()
        while cursor is not None and cursor.parent_id is not None:
            if cursor.parent_id in seen or (exclude_id is not None and cursor.parent_id == exclude_id):
                raise HTTPException(422, "Account hierarchy cannot contain a cycle")
            seen.add(cursor.parent_id)
            cursor = await session.scalar(
                select(Account).where(Account.id == cursor.parent_id, Account.organization_id == organization_id)
            )


# ---- Account categories ---------------------------------------------------------
@router.get("/api/v1/accounting/account-categories")
async def list_account_categories(
    organization_id: UUID = Query(),
    include_inactive: bool = False,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(AccountCategory).where(AccountCategory.organization_id == tenant.organization_id)
    if not include_inactive:
        query = query.where(AccountCategory.is_active.is_(True))
    rows = list((await session.scalars(query.order_by(AccountCategory.code))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/api/v1/accounting/account-categories", status_code=201)
async def create_account_category(
    payload: AccountCategoryInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    category = AccountCategory(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(category)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="account_category.created", entity_type="account_category", entity_id=category.id,
                    metadata={"code": category.code})
    await _commit(session)
    return category


@router.put("/api/v1/accounting/account-categories/{category_id}")
async def update_account_category(
    category_id: UUID, payload: AccountCategoryUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    category = await session.scalar(
        select(AccountCategory).where(
            AccountCategory.id == category_id, AccountCategory.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if category is None:
        raise HTTPException(404, "Account category not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(category, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="account_category.updated", entity_type="account_category", entity_id=category.id)
    await _commit(session)
    return category


# ---- Chart of accounts ----------------------------------------------------------
@router.get("/api/v1/accounting/accounts")
async def list_accounts(
    organization_id: UUID = Query(),
    search: str | None = None,
    account_type: str | None = None,
    parent_id: UUID | None = None,
    include_inactive: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(Account).where(Account.organization_id == tenant.organization_id)
    if not include_inactive:
        query = query.where(Account.is_active.is_(True))
    if account_type:
        query = query.where(Account.account_type == account_type)
    if parent_id is not None:
        query = query.where(Account.parent_id == parent_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(Account.code.ilike(pattern), Account.name.ilike(pattern)))
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list((await session.scalars(query.order_by(Account.code).offset(offset).limit(limit))).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.get("/api/v1/accounting/accounts/tree")
async def account_tree(
    organization_id: UUID = Query(),
    include_inactive: bool = False,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(Account).where(Account.organization_id == tenant.organization_id)
    if not include_inactive:
        query = query.where(Account.is_active.is_(True))
    rows = list((await session.scalars(query.order_by(Account.code))).all())
    nodes = {
        row.id: {
            "id": row.id, "code": row.code, "name": row.name,
            "account_type": row.account_type, "normal_balance": row.normal_balance,
            "is_active": row.is_active, "allow_posting": row.allow_posting,
            "system_role": row.system_role, "parent_id": row.parent_id, "children": [],
        }
        for row in rows
    }
    roots = []
    for row in rows:
        node = nodes[row.id]
        if row.parent_id is not None and row.parent_id in nodes:
            nodes[row.parent_id]["children"].append(node)
        else:
            roots.append(node)
    return {"items": roots, "total": len(rows)}


@router.post("/api/v1/accounting/accounts", status_code=201)
async def create_account(
    payload: AccountInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    await _validate_scope_targets(
        session, tenant.organization_id, category_id=payload.category_id, parent_id=payload.parent_id
    )
    org_currency = await session.scalar(
        select(Organization.currency).where(Organization.id == tenant.organization_id)
    )
    data = payload.model_dump()
    data["normal_balance"] = payload.normal_balance or normal_balance_for(payload.account_type)
    data["currency"] = (payload.currency or org_currency or "USD").upper()
    account = Account(organization_id=tenant.organization_id, is_system=payload.system_role is not None, **data)
    session.add(account)
    await session.flush()
    if payload.parent_id is not None:
        parent = await session.get(Account, payload.parent_id)
        if parent is not None:
            parent.allow_posting = False
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="account.created", entity_type="account", entity_id=account.id,
                    metadata={"code": account.code})
    await _commit(session)
    return account


@router.get("/api/v1/accounting/accounts/{account_id}")
async def get_account_detail(
    account_id: UUID, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    return await get_account(session, tenant.organization_id, account_id)


@router.put("/api/v1/accounting/accounts/{account_id}")
async def update_account(
    account_id: UUID, payload: AccountUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    account = await session.scalar(
        select(Account).where(
            Account.id == account_id, Account.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if account is None:
        raise HTTPException(404, "Account not found")
    updates = payload.model_dump(exclude_unset=True)
    if "category_id" in updates or "parent_id" in updates:
        await _validate_scope_targets(
            session, tenant.organization_id,
            category_id=updates.get("category_id", account.category_id),
            parent_id=updates.get("parent_id", account.parent_id),
            exclude_id=account.id,
        )
    old_parent = account.parent_id
    for field, value in updates.items():
        if field == "normal_balance" and value is None:
            continue
        setattr(account, field, value)
    if "account_type" in updates and "normal_balance" not in updates:
        account.normal_balance = normal_balance_for(account.account_type)
    if "currency" in updates and account.currency:
        account.currency = account.currency.upper()
    if account.system_role is not None:
        account.is_system = True
    if account.parent_id is not None:
        parent = await session.get(Account, account.parent_id)
        if parent is not None:
            parent.allow_posting = False
    if old_parent is not None and old_parent != account.parent_id:
        still_parent = await session.scalar(
            select(func.count()).select_from(Account).where(
                Account.organization_id == tenant.organization_id, Account.parent_id == old_parent
            )
        )
        if not still_parent:
            old = await session.get(Account, old_parent)
            if old is not None:
                old.allow_posting = True
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="account.updated", entity_type="account", entity_id=account.id)
    await _commit(session)
    return account


@router.delete("/api/v1/accounting/accounts/{account_id}")
async def delete_account(
    account_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    account = await session.scalar(
        select(Account).where(
            Account.id == account_id, Account.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if account is None:
        raise HTTPException(404, "Account not found")
    if account.is_system:
        raise HTTPException(409, "System accounts cannot be deleted; deactivate it instead")
    used = await session.scalar(
        select(func.count()).select_from(JournalLine).where(JournalLine.account_id == account.id)
    )
    children = await session.scalar(
        select(func.count()).select_from(Account).where(Account.parent_id == account.id)
    )
    if used or children:
        raise HTTPException(409, "Account has journal history or child accounts; deactivate it instead")
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="account.deleted", entity_type="account", entity_id=account.id,
                    metadata={"code": account.code})
    await session.delete(account)
    await _commit(session)
    return {"status": "deleted"}


@router.post("/api/v1/accounting/setup/defaults")
async def setup_default_chart(
    request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.manage")),
    session: AsyncSession = Depends(get_session),
):
    result = await seed_default_chart(session, tenant.organization_id)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="accounting.default_chart_installed", entity_type="organization",
                    entity_id=tenant.organization_id, metadata=result)
    await _commit(session)
    return result


# ---- Journal entries ------------------------------------------------------------
@router.get("/api/v1/accounting/journal-entries")
async def list_journal_entries(
    organization_id: UUID = Query(),
    status: str | None = None,
    journal_type: str | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(JournalEntry).where(JournalEntry.organization_id == tenant.organization_id)
    if tenant.branch_id is not None:
        query = query.where(JournalEntry.branch_id == tenant.branch_id)
    if status:
        query = query.where(JournalEntry.status == status)
    if journal_type:
        query = query.where(JournalEntry.journal_type == journal_type)
    if date_from is not None:
        query = query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        query = query.where(JournalEntry.entry_date <= date_to)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(or_(
            JournalEntry.number.ilike(pattern),
            JournalEntry.description.ilike(pattern),
            JournalEntry.reference.ilike(pattern),
        ))
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list((await session.scalars(
        query.order_by(JournalEntry.entry_date.desc(), JournalEntry.number.desc()).offset(offset).limit(limit)
    )).all())
    return {"items": rows, "total": total, "offset": offset, "limit": limit}


@router.post("/api/v1/accounting/journal-entries", status_code=201)
async def create_journal(
    payload: JournalEntryInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.post")),
    session: AsyncSession = Depends(get_session),
):
    if payload.branch_id is not None and tenant.branch_id is not None and payload.branch_id != tenant.branch_id:
        raise HTTPException(403, "This operation is outside your branch scope")
    entry = await create_journal_entry(
        session,
        organization_id=tenant.organization_id,
        branch_id=payload.branch_id or tenant.branch_id,
        entry_date=payload.entry_date,
        journal_type=payload.journal_type,
        description=payload.description,
        reference=payload.reference,
        currency=payload.currency,
        idempotency_key=payload.idempotency_key,
        lines=[line.model_dump() for line in payload.lines],
        created_by=tenant.auth.user.id,
        status="posted" if payload.post_immediately else "draft",
    )
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="journal_entry.created", entity_type="journal_entry", entity_id=entry.id,
                    metadata={"number": entry.number, "status": entry.status})
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


@router.get("/api/v1/accounting/journal-entries/{entry_id}")
async def get_journal(
    entry_id: UUID, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    return await _load_entry(session, tenant, entry_id)


@router.put("/api/v1/accounting/journal-entries/{entry_id}")
async def update_journal(
    entry_id: UUID, payload: JournalEntryUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.post")),
    session: AsyncSession = Depends(get_session),
):
    detail = await _load_entry(session, tenant, entry_id, lock=True)
    entry: JournalEntry = detail["entry"]
    if entry.status != "draft":
        raise HTTPException(409, "Only draft journal entries can be edited")
    if payload.branch_id is not None and tenant.branch_id is not None and payload.branch_id != tenant.branch_id:
        raise HTTPException(403, "This operation is outside your branch scope")
    debit_total = Decimal("0")
    credit_total = Decimal("0")
    for line in payload.lines:
        debit_total += money(line.debit)
        credit_total += money(line.credit)
    if money(debit_total) != money(credit_total):
        raise HTTPException(422, "Journal entry is not balanced: debits must equal credits")
    await _validate_posting_accounts(
        session, tenant.organization_id, {line.account_id for line in payload.lines}
    )
    org_currency = await session.scalar(
        select(Organization.currency).where(Organization.id == tenant.organization_id)
    )
    entry.branch_id = payload.branch_id if payload.branch_id is not None else tenant.branch_id
    entry.entry_date = payload.entry_date or entry.entry_date
    entry.journal_type = payload.journal_type
    entry.description = payload.description
    entry.reference = payload.reference
    entry.currency = (payload.currency or org_currency or entry.currency).upper()
    entry.total_debit = money(debit_total)
    entry.total_credit = money(credit_total)
    await session.execute(
        JournalLine.__table__.delete().where(
            JournalLine.journal_entry_id == entry.id,
            JournalLine.organization_id == tenant.organization_id,
        )
    )
    for index, line in enumerate(payload.lines, start=1):
        session.add(JournalLine(
            organization_id=tenant.organization_id, journal_entry_id=entry.id, account_id=line.account_id,
            line_number=index, description=line.description, debit=money(line.debit), credit=money(line.credit),
        ))
    if payload.post_immediately:
        await post_journal_entry(session, entry, tenant.auth.user.id)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="journal_entry.updated", entity_type="journal_entry", entity_id=entry.id)
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


@router.post("/api/v1/accounting/journal-entries/{entry_id}/post")
async def post_journal(
    entry_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.post")),
    session: AsyncSession = Depends(get_session),
):
    detail = await _load_entry(session, tenant, entry_id, lock=True)
    entry: JournalEntry = detail["entry"]
    await post_journal_entry(session, entry, tenant.auth.user.id)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="journal_entry.posted", entity_type="journal_entry", entity_id=entry.id,
                    metadata={"number": entry.number})
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


@router.post("/api/v1/accounting/journal-entries/{entry_id}/reverse")
async def reverse_journal(
    entry_id: UUID, request: Request, organization_id: UUID = Query(),
    reversal_date: date | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.post")),
    session: AsyncSession = Depends(get_session),
):
    detail = await _load_entry(session, tenant, entry_id, lock=True)
    entry: JournalEntry = detail["entry"]
    reversal = await reverse_journal_entry(session, entry, tenant.auth.user.id, reversal_date)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="journal_entry.reversed", entity_type="journal_entry", entity_id=entry.id,
                    metadata={"reversal_id": str(reversal.id), "reversal_number": reversal.number})
    await _commit(session)
    return await _load_entry(session, tenant, reversal.id)


# ---- Reports --------------------------------------------------------------------
@router.get("/api/v1/accounting/summary")
async def get_summary(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    return await accounting_summary(session, organization_id=tenant.organization_id)


@router.get("/api/v1/accounting/trial-balance")
async def get_trial_balance(
    organization_id: UUID = Query(),
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await trial_balance(
        session, organization_id=tenant.organization_id, date_from=date_from, date_to=date_to,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        return _csv_response(
            report["rows"],
            [("code", "Code"), ("name", "Account"), ("account_type", "Type"),
             ("opening_balance", "Opening"), ("debit", "Debit"), ("credit", "Credit"), ("balance", "Balance")],
            "trial-balance.csv",
        )
    return report


@router.get("/api/v1/accounting/ledger")
async def get_ledger(
    account_id: UUID = Query(),
    organization_id: UUID = Query(),
    date_from: date | None = None,
    date_to: date | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    report = await ledger(
        session, organization_id=tenant.organization_id, account_id=account_id,
        date_from=date_from, date_to=date_to,
    )
    if format == "csv":
        return _csv_response(
            [{"opening": report["opening_balance"], **row} for row in report["rows"]],
            [("opening", "Opening"), ("entry_date", "Date"), ("number", "Journal"),
             ("reference", "Reference"), ("description", "Description"), ("debit", "Debit"),
             ("credit", "Credit"), ("balance", "Balance")],
            f"ledger-{report['account'].code}.csv",
        )
    return report


@router.get("/api/v1/accounting/reports/profit-loss")
async def get_profit_loss(
    organization_id: UUID = Query(),
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await profit_and_loss(
        session, organization_id=tenant.organization_id, date_from=date_from, date_to=date_to,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        rows = [{"section": "Revenue", **row} for row in report["revenue"]]
        rows += [{"section": "Expenses", **row} for row in report["expenses"]]
        rows += [
            {"section": "Total", "code": "", "name": "Total revenue", "amount": report["total_revenue"]},
            {"section": "Total", "code": "", "name": "Total expenses", "amount": report["total_expenses"]},
            {"section": "Total", "code": "", "name": "Net profit", "amount": report["net_profit"]},
        ]
        return _csv_response(
            rows,
            [("section", "Section"), ("code", "Code"), ("name", "Account"), ("amount", "Amount")],
            "profit-and-loss.csv",
        )
    return report


@router.get("/api/v1/accounting/reports/balance-sheet")
async def get_balance_sheet(
    organization_id: UUID = Query(),
    as_of: date | None = None,
    branch_id: UUID | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await balance_sheet(
        session, organization_id=tenant.organization_id, as_of=as_of,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        rows = [{"section": "Assets", **row} for row in report["assets"]]
        rows += [{"section": "Liabilities", **row} for row in report["liabilities"]]
        rows += [{"section": "Equity", **row} for row in report["equity"]]
        return _csv_response(
            rows,
            [("section", "Section"), ("code", "Code"), ("name", "Account"), ("amount", "Amount")],
            "balance-sheet.csv",
        )
    return report


# ---- Financial years and periods ------------------------------------------------
def _csv_response(rows: list[dict], headers: list[tuple[str, str]], filename: str) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([label for _, label in headers])
    for row in rows:
        writer.writerow([row.get(key, "") for key, _ in headers])
    return Response(
        output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


async def _get_year(session: AsyncSession, organization_id: UUID, year_id: UUID, *, lock: bool = False) -> FinancialYear:
    query = select(FinancialYear).where(
        FinancialYear.id == year_id, FinancialYear.organization_id == organization_id
    )
    if lock:
        query = query.with_for_update()
    year = await session.scalar(query)
    if year is None:
        raise HTTPException(404, "Financial year not found")
    return year


async def _get_period(session: AsyncSession, organization_id: UUID, period_id: UUID, *, lock: bool = False) -> AccountingPeriod:
    query = select(AccountingPeriod).where(
        AccountingPeriod.id == period_id, AccountingPeriod.organization_id == organization_id
    )
    if lock:
        query = query.with_for_update()
    period = await session.scalar(query)
    if period is None:
        raise HTTPException(404, "Accounting period not found")
    return period


async def _get_bank_account(session: AsyncSession, organization_id: UUID, bank_account_id: UUID, *, lock: bool = False) -> BankAccount:
    query = select(BankAccount).where(
        BankAccount.id == bank_account_id, BankAccount.organization_id == organization_id
    )
    if lock:
        query = query.with_for_update()
    bank = await session.scalar(query)
    if bank is None:
        raise HTTPException(404, "Bank account not found")
    return bank


@router.get("/api/v1/accounting/financial-years")
async def list_financial_years(
    organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    years = await financial_year_options(session, tenant.organization_id)
    periods = list((await session.scalars(
        select(AccountingPeriod).where(AccountingPeriod.organization_id == tenant.organization_id)
        .order_by(AccountingPeriod.start_date)
    )).all())
    by_year: dict[UUID, list[AccountingPeriod]] = {}
    for period in periods:
        by_year.setdefault(period.financial_year_id, []).append(period)
    return {
        "items": [
            {**{column.key: getattr(year, column.key) for column in FinancialYear.__table__.columns}, "periods": by_year.get(year.id, [])}
            for year in years
        ],
        "total": len(years),
    }


@router.post("/api/v1/accounting/financial-years", status_code=201)
async def create_financial_year(
    payload: FinancialYearInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    year = FinancialYear(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(year)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="financial_year.created", entity_type="financial_year", entity_id=year.id,
                    metadata={"name": year.name})
    await _commit(session)
    return year


@router.put("/api/v1/accounting/financial-years/{year_id}")
async def update_financial_year(
    year_id: UUID, payload: FinancialYearUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    year = await _get_year(session, tenant.organization_id, year_id, lock=True)
    updates = payload.model_dump(exclude_unset=True)
    start = updates.get("start_date", year.start_date)
    end = updates.get("end_date", year.end_date)
    if end < start:
        raise HTTPException(422, "Financial year end date cannot precede its start date")
    for field, value in updates.items():
        setattr(year, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="financial_year.updated", entity_type="financial_year", entity_id=year.id)
    await _commit(session)
    return year


@router.post("/api/v1/accounting/financial-years/{year_id}/close")
async def close_financial_year(
    year_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    year = await _get_year(session, tenant.organization_id, year_id, lock=True)
    if year.status != "open":
        raise HTTPException(409, "Only open financial years can be closed")
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    year.status = "closed"
    year.closed_at = now
    year.closed_by = tenant.auth.user.id
    periods = list((await session.scalars(
        select(AccountingPeriod).where(
            AccountingPeriod.organization_id == tenant.organization_id,
            AccountingPeriod.financial_year_id == year.id,
            AccountingPeriod.status == "open",
        ).with_for_update()
    )).all())
    for period in periods:
        period.status = "closed"
        period.closed_at = now
        period.closed_by = tenant.auth.user.id
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="financial_year.closed", entity_type="financial_year", entity_id=year.id,
                    metadata={"periods_closed": len(periods)})
    await _commit(session)
    return year


@router.post("/api/v1/accounting/financial-years/{year_id}/reopen")
async def reopen_financial_year(
    year_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.reopen")),
    session: AsyncSession = Depends(get_session),
):
    year = await _get_year(session, tenant.organization_id, year_id, lock=True)
    if year.status == "open":
        raise HTTPException(409, "Financial year is already open")
    year.status = "open"
    year.closed_at = None
    year.closed_by = None
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="financial_year.reopened", entity_type="financial_year", entity_id=year.id)
    await _commit(session)
    return year


@router.get("/api/v1/accounting/periods")
async def list_periods(
    organization_id: UUID = Query(),
    financial_year_id: UUID | None = None,
    status: str | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(AccountingPeriod).where(AccountingPeriod.organization_id == tenant.organization_id)
    if financial_year_id is not None:
        query = query.where(AccountingPeriod.financial_year_id == financial_year_id)
    if status:
        query = query.where(AccountingPeriod.status == status)
    rows = list((await session.scalars(query.order_by(AccountingPeriod.start_date))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/api/v1/accounting/periods", status_code=201)
async def create_period(
    payload: AccountingPeriodInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    year = await _get_year(session, tenant.organization_id, payload.financial_year_id)
    if payload.start_date < year.start_date or payload.end_date > year.end_date:
        raise HTTPException(422, "Accounting period must fall inside its financial year")
    overlap = await session.scalar(
        select(AccountingPeriod.id).where(
            AccountingPeriod.organization_id == tenant.organization_id,
            AccountingPeriod.start_date <= payload.end_date,
            AccountingPeriod.end_date >= payload.start_date,
        )
    )
    if overlap is not None:
        raise HTTPException(409, "Accounting periods cannot overlap")
    period = AccountingPeriod(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(period)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="accounting_period.created", entity_type="accounting_period", entity_id=period.id,
                    metadata={"name": period.name})
    await _commit(session)
    return period


@router.put("/api/v1/accounting/periods/{period_id}")
async def update_period(
    period_id: UUID, payload: AccountingPeriodUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    period = await _get_period(session, tenant.organization_id, period_id, lock=True)
    if period.status != "open":
        raise HTTPException(409, "Closed or locked periods cannot be edited")
    updates = payload.model_dump(exclude_unset=True)
    start = updates.get("start_date", period.start_date)
    end = updates.get("end_date", period.end_date)
    if end < start:
        raise HTTPException(422, "Accounting period end date cannot precede its start date")
    year = await _get_year(session, tenant.organization_id, period.financial_year_id)
    if start < year.start_date or end > year.end_date:
        raise HTTPException(422, "Accounting period must fall inside its financial year")
    overlap = await session.scalar(
        select(AccountingPeriod.id).where(
            AccountingPeriod.organization_id == tenant.organization_id,
            AccountingPeriod.id != period.id,
            AccountingPeriod.start_date <= end,
            AccountingPeriod.end_date >= start,
        )
    )
    if overlap is not None:
        raise HTTPException(409, "Accounting periods cannot overlap")
    for field, value in updates.items():
        setattr(period, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="accounting_period.updated", entity_type="accounting_period", entity_id=period.id)
    await _commit(session)
    return period


@router.post("/api/v1/accounting/periods/{period_id}/close")
async def close_period(
    period_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.manage")),
    session: AsyncSession = Depends(get_session),
):
    period = await _get_period(session, tenant.organization_id, period_id, lock=True)
    if period.status != "open":
        raise HTTPException(409, "Only open accounting periods can be closed")
    period.status = "closed"
    period.closed_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
    period.closed_by = tenant.auth.user.id
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="accounting_period.closed", entity_type="accounting_period", entity_id=period.id,
                    metadata={"name": period.name})
    await _commit(session)
    return period


@router.post("/api/v1/accounting/periods/{period_id}/reopen")
async def reopen_period(
    period_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.periods.reopen")),
    session: AsyncSession = Depends(get_session),
):
    period = await _get_period(session, tenant.organization_id, period_id, lock=True)
    if period.status == "open":
        raise HTTPException(409, "Accounting period is already open")
    year = await _get_year(session, tenant.organization_id, period.financial_year_id)
    if year.status != "open":
        raise HTTPException(409, "Reopen the financial year before reopening its periods")
    period.status = "open"
    period.closed_at = None
    period.closed_by = None
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="accounting_period.reopened", entity_type="accounting_period", entity_id=period.id)
    await _commit(session)
    return period


# ---- Tax configuration ----------------------------------------------------------
async def _get_tax_category(session: AsyncSession, organization_id: UUID, category_id: UUID) -> TaxCategory:
    category = await session.scalar(
        select(TaxCategory).where(TaxCategory.id == category_id, TaxCategory.organization_id == organization_id)
    )
    if category is None:
        raise HTTPException(404, "Tax category not found")
    return category


@router.get("/api/v1/accounting/tax-categories")
async def list_tax_categories(
    organization_id: UUID = Query(), include_inactive: bool = False,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(TaxCategory).where(TaxCategory.organization_id == tenant.organization_id)
    if not include_inactive:
        query = query.where(TaxCategory.is_active.is_(True))
    rows = list((await session.scalars(query.order_by(TaxCategory.code))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/api/v1/accounting/tax-categories", status_code=201)
async def create_tax_category(
    payload: TaxCategoryInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.tax.manage")),
    session: AsyncSession = Depends(get_session),
):
    category = TaxCategory(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(category)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="tax_category.created", entity_type="tax_category", entity_id=category.id)
    await _commit(session)
    return category


@router.put("/api/v1/accounting/tax-categories/{category_id}")
async def update_tax_category(
    category_id: UUID, payload: TaxCategoryUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.tax.manage")),
    session: AsyncSession = Depends(get_session),
):
    category = await session.scalar(
        select(TaxCategory).where(
            TaxCategory.id == category_id, TaxCategory.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if category is None:
        raise HTTPException(404, "Tax category not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(category, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="tax_category.updated", entity_type="tax_category", entity_id=category.id)
    await _commit(session)
    return category


@router.get("/api/v1/accounting/tax-rates")
async def list_tax_rates(
    organization_id: UUID = Query(), include_inactive: bool = False,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(TaxRate).where(TaxRate.organization_id == tenant.organization_id)
    if not include_inactive:
        query = query.where(TaxRate.is_active.is_(True))
    rows = list((await session.scalars(query.order_by(TaxRate.code))).all())
    return {"items": rows, "total": len(rows)}


@router.post("/api/v1/accounting/tax-rates", status_code=201)
async def create_tax_rate(
    payload: TaxRateInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.tax.manage")),
    session: AsyncSession = Depends(get_session),
):
    if payload.tax_category_id is not None:
        await _get_tax_category(session, tenant.organization_id, payload.tax_category_id)
    rate = TaxRate(organization_id=tenant.organization_id, **payload.model_dump())
    session.add(rate)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="tax_rate.created", entity_type="tax_rate", entity_id=rate.id,
                    metadata={"code": rate.code, "rate": str(rate.rate)})
    await _commit(session)
    return rate


@router.put("/api/v1/accounting/tax-rates/{rate_id}")
async def update_tax_rate(
    rate_id: UUID, payload: TaxRateUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.tax.manage")),
    session: AsyncSession = Depends(get_session),
):
    rate = await session.scalar(
        select(TaxRate).where(
            TaxRate.id == rate_id, TaxRate.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if rate is None:
        raise HTTPException(404, "Tax rate not found")
    updates = payload.model_dump(exclude_unset=True)
    if "tax_category_id" in updates and updates["tax_category_id"] is not None:
        await _get_tax_category(session, tenant.organization_id, updates["tax_category_id"])
    for field, value in updates.items():
        setattr(rate, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="tax_rate.updated", entity_type="tax_rate", entity_id=rate.id)
    await _commit(session)
    return rate


# ---- Bank accounts and reconciliation -------------------------------------------
@router.get("/api/v1/accounting/bank-accounts")
async def list_bank_accounts(
    organization_id: UUID = Query(), branch_id: UUID | None = None,
    include_inactive: bool = False,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    summary = await bank_summary(
        session, organization_id=tenant.organization_id, branch_id=tenant.branch_id or branch_id
    )
    accounts = summary["accounts"]
    if not include_inactive:
        accounts = [row for row in accounts if row["is_active"]]
    return {"items": accounts, "total": len(accounts), "total_gl_balance": summary["total_gl_balance"],
            "total_unreconciled": summary["total_unreconciled"]}


@router.post("/api/v1/accounting/bank-accounts", status_code=201)
async def create_bank_account(
    payload: BankAccountInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, payload.branch_id)
    account = await get_account(session, tenant.organization_id, payload.account_id)
    if account.account_type != "asset":
        raise HTTPException(422, "Bank accounts must map to an asset account")
    if not account.allow_posting or not account.is_active:
        raise HTTPException(422, "Bank accounts must map to an active posting account")
    data = payload.model_dump()
    data["branch_id"] = payload.branch_id or tenant.branch_id
    data["currency"] = (payload.currency or account.currency).upper()
    bank = BankAccount(organization_id=tenant.organization_id, **data)
    session.add(bank)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_account.created", entity_type="bank_account", entity_id=bank.id,
                    metadata={"name": bank.name})
    await _commit(session)
    return bank


@router.put("/api/v1/accounting/bank-accounts/{bank_account_id}")
async def update_bank_account(
    bank_account_id: UUID, payload: BankAccountUpdate, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    bank = await _get_bank_account(session, tenant.organization_id, bank_account_id, lock=True)
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("branch_id") is not None:
        _branch_scope(tenant, updates["branch_id"])
    if "account_id" in updates:
        account = await get_account(session, tenant.organization_id, updates["account_id"])
        if account.account_type != "asset":
            raise HTTPException(422, "Bank accounts must map to an asset account")
    if "currency" in updates and updates["currency"]:
        updates["currency"] = updates["currency"].upper()
    for field, value in updates.items():
        setattr(bank, field, value)
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_account.updated", entity_type="bank_account", entity_id=bank.id)
    await _commit(session)
    return bank


@router.delete("/api/v1/accounting/bank-accounts/{bank_account_id}")
async def deactivate_bank_account(
    bank_account_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    bank = await _get_bank_account(session, tenant.organization_id, bank_account_id, lock=True)
    bank.is_active = False
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_account.deactivated", entity_type="bank_account", entity_id=bank.id)
    await _commit(session)
    return {"status": "deactivated"}


@router.get("/api/v1/accounting/bank-statement-lines")
async def list_bank_statement_lines(
    organization_id: UUID = Query(), bank_account_id: UUID | None = None,
    status: str | None = None, date_from: date | None = None, date_to: date | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    query = select(BankStatementLine).where(BankStatementLine.organization_id == tenant.organization_id)
    if bank_account_id is not None:
        bank = await _get_bank_account(session, tenant.organization_id, bank_account_id)
        _branch_scope(tenant, bank.branch_id)
        query = query.where(BankStatementLine.bank_account_id == bank_account_id)
    if status:
        query = query.where(BankStatementLine.status == status)
    if date_from is not None:
        query = query.where(BankStatementLine.statement_date >= date_from)
    if date_to is not None:
        query = query.where(BankStatementLine.statement_date <= date_to)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list((await session.scalars(query.order_by(BankStatementLine.statement_date.desc()).offset(offset).limit(limit))).all())
    return {"items": rows, "total": int(total), "offset": offset, "limit": limit}


@router.post("/api/v1/accounting/bank-statement-lines", status_code=201)
async def create_bank_statement_line(
    payload: BankStatementLineInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    bank = await _get_bank_account(session, tenant.organization_id, payload.bank_account_id)
    _branch_scope(tenant, bank.branch_id)
    line = BankStatementLine(
        organization_id=tenant.organization_id,
        created_by=tenant.auth.user.id,
        **payload.model_dump(),
    )
    session.add(line)
    await session.flush()
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_statement_line.created", entity_type="bank_statement_line", entity_id=line.id,
                    metadata={"amount": str(line.amount)})
    await _commit(session)
    return line


@router.get("/api/v1/accounting/bank-statement-lines/{line_id}/candidates")
async def get_reconciliation_candidates(
    line_id: UUID, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.reconcile")),
    session: AsyncSession = Depends(get_session),
):
    line = await session.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == line_id, BankStatementLine.organization_id == tenant.organization_id
        )
    )
    if line is None:
        raise HTTPException(404, "Bank statement line not found")
    bank = await _get_bank_account(session, tenant.organization_id, line.bank_account_id)
    _branch_scope(tenant, bank.branch_id)
    return {"items": await reconciliation_candidates(
        session, organization_id=tenant.organization_id, statement_line=line
    )}


@router.post("/api/v1/accounting/bank-reconciliation/match")
async def reconcile_statement_line(
    payload: ReconciliationMatchInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.reconcile")),
    session: AsyncSession = Depends(get_session),
):
    line = await session.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == payload.statement_line_id,
            BankStatementLine.organization_id == tenant.organization_id,
        ).with_for_update()
    )
    if line is None:
        raise HTTPException(404, "Bank statement line not found")
    bank = await _get_bank_account(session, tenant.organization_id, line.bank_account_id)
    _branch_scope(tenant, bank.branch_id)
    await match_statement_line(
        session, organization_id=tenant.organization_id, statement_line=line,
        journal_entry_id=payload.journal_entry_id, user_id=tenant.auth.user.id,
    )
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_statement_line.reconciled", entity_type="bank_statement_line", entity_id=line.id,
                    metadata={"journal_entry_id": str(payload.journal_entry_id)})
    await _commit(session)
    return line


@router.post("/api/v1/accounting/bank-reconciliation/unmatch/{line_id}")
async def unmatch_statement_line(
    line_id: UUID, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.reconcile")),
    session: AsyncSession = Depends(get_session),
):
    line = await session.scalar(
        select(BankStatementLine).where(
            BankStatementLine.id == line_id, BankStatementLine.organization_id == tenant.organization_id
        ).with_for_update()
    )
    if line is None:
        raise HTTPException(404, "Bank statement line not found")
    if line.status != "reconciled":
        raise HTTPException(409, "Statement line is not reconciled")
    bank = await _get_bank_account(session, tenant.organization_id, line.bank_account_id)
    _branch_scope(tenant, bank.branch_id)
    line.status = "unreconciled"
    line.matched_journal_entry_id = None
    line.reconciled_at = None
    line.reconciled_by = None
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_statement_line.unreconciled", entity_type="bank_statement_line", entity_id=line.id)
    await _commit(session)
    return line


@router.post("/api/v1/accounting/bank-transfers", status_code=201)
async def create_bank_transfer(
    payload: BankTransferInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    source = await _get_bank_account(session, tenant.organization_id, payload.from_bank_account_id)
    destination = await _get_bank_account(session, tenant.organization_id, payload.to_bank_account_id)
    _branch_scope(tenant, source.branch_id)
    _branch_scope(tenant, destination.branch_id)
    if not source.is_active or not destination.is_active:
        raise HTTPException(422, "Both bank accounts must be active")
    source_account = await get_account(session, tenant.organization_id, source.account_id)
    destination_account = await get_account(session, tenant.organization_id, destination.account_id)
    entry_date = payload.transfer_date or date.today()
    entry = await create_journal_entry(
        session,
        organization_id=tenant.organization_id,
        branch_id=source.branch_id or tenant.branch_id,
        entry_date=entry_date,
        journal_type="bank_transfer",
        description=payload.description or f"Bank transfer {source.name} to {destination.name}",
        reference=payload.reference,
        currency=source.currency,
        idempotency_key=payload.idempotency_key or f"bank-transfer:{uuid.uuid4()}",
        lines=[
            {"account_id": destination_account.id, "debit": payload.amount, "credit": 0,
             "description": f"Transfer in from {source.name}"},
            {"account_id": source_account.id, "debit": 0, "credit": payload.amount,
             "description": f"Transfer out to {destination.name}"},
        ],
        created_by=tenant.auth.user.id,
        status="posted",
        source_type="bank_transfer",
        source_id=uuid.uuid4(),
        attributes={"from_bank_account_id": str(source.id), "to_bank_account_id": str(destination.id)},
    )
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="bank_transfer.created", entity_type="journal_entry", entity_id=entry.id,
                    metadata={"amount": str(payload.amount)})
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


@router.post("/api/v1/accounting/cash/receipts", status_code=201)
async def create_cash_receipt(
    payload: CashTransactionInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    cash = await get_account(session, tenant.organization_id, payload.account_id)
    counter = await get_account(session, tenant.organization_id, payload.counter_account_id)
    if cash.system_role not in ("cash", "bank"):
        raise HTTPException(422, "Receipt account must be a cash or bank account")
    entry = await create_journal_entry(
        session, organization_id=tenant.organization_id, branch_id=tenant.branch_id,
        entry_date=payload.transaction_date or date.today(), journal_type="cash_receipt",
        description=payload.description or "Cash receipt", reference=payload.reference,
        currency=cash.currency, idempotency_key=payload.idempotency_key or f"cash-receipt:{uuid.uuid4()}",
        lines=[
            {"account_id": cash.id, "debit": payload.amount, "credit": 0, "description": payload.description},
            {"account_id": counter.id, "debit": 0, "credit": payload.amount, "description": payload.description},
        ],
        created_by=tenant.auth.user.id, status="posted", source_type="cash_receipt", source_id=uuid.uuid4(),
    )
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="cash_receipt.created", entity_type="journal_entry", entity_id=entry.id)
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


@router.post("/api/v1/accounting/cash/payments", status_code=201)
async def create_cash_payment(
    payload: CashTransactionInput, request: Request, organization_id: UUID = Query(),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.bank.manage")),
    session: AsyncSession = Depends(get_session),
):
    cash = await get_account(session, tenant.organization_id, payload.account_id)
    counter = await get_account(session, tenant.organization_id, payload.counter_account_id)
    if cash.system_role not in ("cash", "bank"):
        raise HTTPException(422, "Payment account must be a cash or bank account")
    entry = await create_journal_entry(
        session, organization_id=tenant.organization_id, branch_id=tenant.branch_id,
        entry_date=payload.transaction_date or date.today(), journal_type="cash_payment",
        description=payload.description or "Cash payment", reference=payload.reference,
        currency=cash.currency, idempotency_key=payload.idempotency_key or f"cash-payment:{uuid.uuid4()}",
        lines=[
            {"account_id": counter.id, "debit": payload.amount, "credit": 0, "description": payload.description},
            {"account_id": cash.id, "debit": 0, "credit": payload.amount, "description": payload.description},
        ],
        created_by=tenant.auth.user.id, status="posted", source_type="cash_payment", source_id=uuid.uuid4(),
    )
    add_audit_event(session, request, organization_id=tenant.organization_id, user_id=tenant.auth.user.id,
                    action="cash_payment.created", entity_type="journal_entry", entity_id=entry.id)
    await _commit(session)
    return await _load_entry(session, tenant, entry.id)


# ---- Receivables, payables, and financial reports ------------------------------
@router.get("/api/v1/accounting/receivables/aging")
async def get_receivable_aging(
    organization_id: UUID = Query(), as_of: date | None = None, customer_id: UUID | None = None,
    branch_id: UUID | None = None, format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.receivables.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await receivable_aging(
        session, organization_id=tenant.organization_id, as_of=as_of, customer_id=customer_id,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        return _csv_response(
            report["rows"],
            [("customer_name", "Customer"), ("number", "Invoice"), ("issue_date", "Issued"),
             ("due_date", "Due"), ("grand_total", "Invoice total"), ("paid_amount", "Paid"),
             ("credited_amount", "Credited"), ("outstanding", "Outstanding"),
             ("days_overdue", "Days overdue"), ("bucket", "Bucket"), ("currency", "Currency")],
            f"ar-aging-{report['as_of']}.csv",
        )
    return report


@router.get("/api/v1/accounting/receivables/customers")
async def get_customer_balances(
    organization_id: UUID = Query(), as_of: date | None = None, branch_id: UUID | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.receivables.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await receivable_aging(
        session, organization_id=tenant.organization_id, as_of=as_of,
        branch_id=tenant.branch_id or branch_id,
    )
    return {"items": report["customers"], "total_outstanding": report["total_outstanding"], "as_of": report["as_of"]}


@router.get("/api/v1/accounting/receivables/customers/{customer_id}/statement")
async def get_customer_statement(
    customer_id: UUID, organization_id: UUID = Query(),
    date_from: date | None = None, date_to: date | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.receivables.manage")),
    session: AsyncSession = Depends(get_session),
):
    statement = await customer_statement(
        session, organization_id=tenant.organization_id, customer_id=customer_id,
        date_from=date_from, date_to=date_to,
    )
    if format == "csv":
        return _csv_response(
            statement["items"],
            [("date", "Date"), ("type", "Type"), ("number", "Reference"), ("description", "Description"),
             ("debit", "Debit"), ("credit", "Credit"), ("balance", "Balance"), ("currency", "Currency")],
            f"customer-statement-{customer_id}.csv",
        )
    return statement


@router.get("/api/v1/accounting/payables/aging")
async def get_payable_aging(
    organization_id: UUID = Query(), as_of: date | None = None, supplier_id: UUID | None = None,
    branch_id: UUID | None = None, format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.payables.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await payable_aging(
        session, organization_id=tenant.organization_id, as_of=as_of, supplier_id=supplier_id,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        return _csv_response(
            report["rows"],
            [("supplier_name", "Supplier"), ("number", "Bill"), ("supplier_invoice_number", "Supplier invoice"),
             ("issue_date", "Issued"), ("due_date", "Due"), ("bill_total", "Bill total"),
             ("paid_amount", "Paid"), ("outstanding", "Outstanding"), ("days_overdue", "Days overdue"),
             ("bucket", "Bucket"), ("currency", "Currency")],
            f"ap-aging-{report['as_of']}.csv",
        )
    return report


@router.get("/api/v1/accounting/payables/suppliers")
async def get_supplier_balances(
    organization_id: UUID = Query(), as_of: date | None = None, branch_id: UUID | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.payables.manage")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await payable_aging(
        session, organization_id=tenant.organization_id, as_of=as_of,
        branch_id=tenant.branch_id or branch_id,
    )
    return {"items": report["suppliers"], "total_outstanding": report["total_outstanding"], "as_of": report["as_of"]}


@router.get("/api/v1/accounting/payables/suppliers/{supplier_id}/statement")
async def get_supplier_statement(
    supplier_id: UUID, organization_id: UUID = Query(),
    date_from: date | None = None, date_to: date | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.payables.manage")),
    session: AsyncSession = Depends(get_session),
):
    statement = await supplier_statement(
        session, organization_id=tenant.organization_id, supplier_id=supplier_id,
        date_from=date_from, date_to=date_to,
    )
    if format == "csv":
        return _csv_response(
            statement["items"],
            [("date", "Date"), ("type", "Type"), ("number", "Reference"), ("description", "Description"),
             ("debit", "Debit"), ("credit", "Credit"), ("balance", "Balance"), ("currency", "Currency")],
            f"supplier-statement-{supplier_id}.csv",
        )
    return statement


@router.get("/api/v1/accounting/reports/cash-bank")
async def get_cash_bank_summary(
    organization_id: UUID = Query(), branch_id: UUID | None = None,
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    return await bank_summary(
        session, organization_id=tenant.organization_id, branch_id=tenant.branch_id or branch_id
    )


@router.get("/api/v1/accounting/reports/cash-flow")
async def get_cash_flow(
    organization_id: UUID = Query(), date_from: date | None = None, date_to: date | None = None,
    branch_id: UUID | None = None, format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await cash_flow(
        session, organization_id=tenant.organization_id, date_from=date_from, date_to=date_to,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        rows = []
        for section in report["sections"]:
            for item in section["items"]:
                rows.append({
                    "category": section["category"], "code": item["code"], "name": item["name"],
                    "amount": item["amount"],
                })
        return _csv_response(
            rows,
            [("category", "Category"), ("code", "Code"), ("name", "Account"), ("amount", "Amount")],
            "cash-flow.csv",
        )
    return report


@router.get("/api/v1/accounting/reports/tax-summary")
async def get_tax_summary(
    organization_id: UUID = Query(), date_from: date | None = None, date_to: date | None = None,
    branch_id: UUID | None = None, format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await tax_summary(
        session, organization_id=tenant.organization_id, date_from=date_from, date_to=date_to,
        branch_id=tenant.branch_id or branch_id,
    )
    if format == "csv":
        return _csv_response(
            report["rows"],
            [("code", "Code"), ("name", "Account"), ("role", "Role"), ("debit", "Debit"),
             ("credit", "Credit"), ("tax_collected", "Tax collected"), ("tax_paid", "Tax paid")],
            "tax-summary.csv",
        )
    return report


@router.get("/api/v1/accounting/reports/journal")
async def get_journal_report(
    organization_id: UUID = Query(), date_from: date | None = None, date_to: date | None = None,
    journal_type: str | None = None, status: str | None = None,
    branch_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
    format: str = Query("json", pattern="^(json|csv)$"),
    tenant: TenantAuthorizationContext = Depends(require_permission("accounting.read")),
    session: AsyncSession = Depends(get_session),
):
    _branch_scope(tenant, branch_id)
    report = await journal_report(
        session, organization_id=tenant.organization_id, date_from=date_from, date_to=date_to,
        journal_type=journal_type, status=status, branch_id=tenant.branch_id or branch_id,
        offset=offset, limit=limit,
    )
    if format == "csv":
        return _csv_response(
            [
                {
                    "number": entry.number, "entry_date": entry.entry_date, "journal_type": entry.journal_type,
                    "status": entry.status, "reference": entry.reference, "description": entry.description,
                    "total_debit": entry.total_debit, "total_credit": entry.total_credit,
                    "currency": entry.currency,
                }
                for entry in report["items"]
            ],
            [("number", "Journal"), ("entry_date", "Date"), ("journal_type", "Type"), ("status", "Status"),
             ("reference", "Reference"), ("description", "Description"), ("total_debit", "Debit"),
             ("total_credit", "Credit"), ("currency", "Currency")],
            "journal-report.csv",
        )
    return report
