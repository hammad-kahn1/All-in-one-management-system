"""Accounting domain services: chart of accounts, journals, posting, and reports."""

from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account, AccountCategory, AccountingPeriod, AccountingSequence, BankAccount,
    BankStatementLine, CreditNote, Customer, FinancialYear, Invoice, InvoiceItem, JournalEntry, JournalLine,
    Organization, Payment, PaymentAllocation, Refund, Supplier, SupplierBill, SupplierBillItem,
    SupplierPayment, TaxCategory, TaxRate,
)

CENT = Decimal("0.01")
POSTED_STATES = ("posted", "reversed")

DEFAULT_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("100", "Assets"),
    ("200", "Liabilities"),
    ("300", "Equity"),
    ("400", "Revenue"),
    ("500", "Expenses"),
)

# (code, name, account_type, parent_code, system_role)
DEFAULT_ACCOUNTS: tuple[tuple[str, str, str, str | None, str | None], ...] = (
    ("1000", "Assets", "asset", None, None),
    ("1100", "Current Assets", "asset", "1000", None),
    ("1110", "Cash on Hand", "asset", "1100", "cash"),
    ("1120", "Bank Accounts", "asset", "1100", "bank"),
    ("1130", "Accounts Receivable", "asset", "1100", "accounts_receivable"),
    ("1140", "Inventory", "asset", "1100", "inventory"),
    ("1150", "Tax Receivable", "asset", "1100", "tax_receivable"),
    ("1500", "Fixed Assets", "asset", "1000", None),
    ("2000", "Liabilities", "liability", None, None),
    ("2100", "Current Liabilities", "liability", "2000", None),
    ("2110", "Accounts Payable", "liability", "2100", "accounts_payable"),
    ("2120", "Tax Payable", "liability", "2100", "tax_payable"),
    ("2130", "Accrued Liabilities", "liability", "2100", None),
    ("3000", "Equity", "equity", None, None),
    ("3110", "Retained Earnings", "equity", "3000", "retained_earnings"),
    ("3190", "Opening Balance Equity", "equity", "3000", "opening_balance_equity"),
    ("4000", "Revenue", "revenue", None, None),
    ("4100", "Sales Revenue", "revenue", "4000", "sales_revenue"),
    ("4900", "Other Income", "revenue", "4000", None),
    ("5000", "Expenses", "expense", None, None),
    ("5100", "Cost of Goods Sold", "expense", "5000", "cost_of_goods_sold"),
    ("5200", "Purchases", "expense", "5000", "purchases"),
    ("5300", "General & Administrative Expenses", "expense", "5000", "general_expense"),
    ("5400", "Payroll Expense", "expense", "5000", None),
)


def money(value: Decimal | int | float | str) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def normal_balance_for(account_type: str) -> str:
    return "debit" if account_type in {"asset", "expense"} else "credit"


def _signed_opening(account: Account) -> Decimal:
    return account.opening_balance if account.normal_balance == "debit" else -account.opening_balance


async def lock_organization(session: AsyncSession, organization_id: UUID) -> Organization:
    org = await session.scalar(select(Organization).where(Organization.id == organization_id).with_for_update())
    if org is None:
        raise HTTPException(404, "Organization not found")
    return org


async def ensure_period_open(session: AsyncSession, organization_id: UUID, entry_date: date) -> AccountingPeriod | None:
    """Reject postings into closed or locked periods once periods are configured."""
    period_count = await session.scalar(
        select(func.count()).select_from(AccountingPeriod).where(
            AccountingPeriod.organization_id == organization_id
        )
    )
    if not period_count:
        return None
    period = await session.scalar(
        select(AccountingPeriod)
        .where(
            AccountingPeriod.organization_id == organization_id,
            AccountingPeriod.start_date <= entry_date,
            AccountingPeriod.end_date >= entry_date,
        )
        .order_by(AccountingPeriod.start_date.desc())
        .limit(1)
    )
    if period is None:
        raise HTTPException(422, f"No accounting period covers {entry_date.isoformat()}")
    if period.status != "open":
        raise HTTPException(409, f"Accounting period {period.name} is {period.status}; posting is restricted")
    return period


async def next_journal_number(
    session: AsyncSession, *, organization_id: UUID, branch_id: UUID | None
) -> str:
    await lock_organization(session, organization_id)
    stmt = select(AccountingSequence).where(
        AccountingSequence.organization_id == organization_id,
        AccountingSequence.document_type == "journal_entry",
    )
    stmt = stmt.where(
        AccountingSequence.branch_id.is_(None) if branch_id is None
        else AccountingSequence.branch_id == branch_id
    ).with_for_update()
    seq = await session.scalar(stmt)
    if seq is None:
        seq = AccountingSequence(
            organization_id=organization_id, branch_id=branch_id,
            document_type="journal_entry", prefix="JE", next_number=1,
        )
        session.add(seq)
        await session.flush()
    value = f"{seq.prefix}-{seq.next_number:06d}"
    seq.next_number += 1
    return value


async def get_account(session: AsyncSession, organization_id: UUID, account_id: UUID) -> Account:
    account = await session.scalar(
        select(Account).where(Account.id == account_id, Account.organization_id == organization_id)
    )
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


async def get_account_by_role(session: AsyncSession, organization_id: UUID, role: str) -> Account | None:
    return await session.scalar(
        select(Account).where(
            Account.organization_id == organization_id,
            Account.system_role == role,
            Account.is_active.is_(True),
        )
    )


async def _validate_posting_accounts(
    session: AsyncSession, organization_id: UUID, account_ids: set[UUID]
) -> dict[UUID, Account]:
    accounts = {
        row.id: row
        for row in (
            await session.scalars(
                select(Account).where(
                    Account.organization_id == organization_id,
                    Account.id.in_(account_ids),
                )
            )
        ).all()
    }
    if len(accounts) != len(account_ids):
        raise HTTPException(422, "A journal line references an account outside this organization")
    for account in accounts.values():
        if not account.is_active:
            raise HTTPException(422, f"Account {account.code} is inactive")
        if not account.allow_posting:
            raise HTTPException(422, f"Account {account.code} does not allow posting")
    parent_ids = set(
        (
            await session.scalars(
                select(Account.parent_id).where(
                    Account.organization_id == organization_id,
                    Account.parent_id.in_(account_ids),
                )
            )
        ).all()
    )
    if parent_ids:
        codes = ", ".join(sorted(accounts[pid].code for pid in parent_ids if pid in accounts))
        raise HTTPException(422, f"Post to a child account, not its parent ({codes})")
    return accounts


async def create_journal_entry(
    session: AsyncSession,
    *,
    organization_id: UUID,
    branch_id: UUID | None,
    entry_date: date | None,
    journal_type: str,
    description: str | None,
    reference: str | None,
    currency: str | None,
    idempotency_key: str | None,
    lines: list[dict],
    created_by: UUID,
    status: str = "draft",
    source_type: str | None = None,
    source_id: UUID | None = None,
    attributes: dict | None = None,
) -> JournalEntry:
    if idempotency_key:
        existing = await session.scalar(
            select(JournalEntry).where(
                JournalEntry.organization_id == organization_id,
                JournalEntry.idempotency_key == idempotency_key,
                JournalEntry.status != "cancelled",
            )
        )
        if existing is not None:
            return existing
    if len(lines) < 2:
        raise HTTPException(422, "A journal entry requires at least two lines")

    org = await session.get(Organization, organization_id)
    if org is None:
        raise HTTPException(404, "Organization not found")

    normalized: list[dict] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for line in lines:
        debit = money(line.get("debit") or 0)
        credit = money(line.get("credit") or 0)
        if debit < 0 or credit < 0 or (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
            raise HTTPException(422, "Each journal line must contain exactly one non-zero debit or credit")
        normalized.append({
            "account_id": line["account_id"],
            "description": line.get("description"),
            "debit": debit,
            "credit": credit,
        })
        total_debit += debit
        total_credit += credit

    total_debit = money(total_debit)
    total_credit = money(total_credit)
    if total_debit != total_credit:
        raise HTTPException(422, "Journal entry is not balanced: debits must equal credits")

    await _validate_posting_accounts(
        session, organization_id, {line["account_id"] for line in normalized}
    )
    effective_date = entry_date or date.today()
    if status == "posted":
        await ensure_period_open(session, organization_id, effective_date)
    number = await next_journal_number(session, organization_id=organization_id, branch_id=branch_id)
    now = datetime.now(UTC)
    entry = JournalEntry(
        organization_id=organization_id,
        branch_id=branch_id,
        number=number,
        idempotency_key=idempotency_key,
        entry_date=effective_date,
        journal_type=journal_type,
        source_type=source_type,
        source_id=source_id,
        reference=reference,
        description=description,
        status=status,
        currency=(currency or org.currency).upper(),
        total_debit=total_debit,
        total_credit=total_credit,
        created_by=created_by,
        posted_by=created_by if status == "posted" else None,
        posted_at=now if status == "posted" else None,
        attributes=attributes or {},
    )
    session.add(entry)
    await session.flush()
    for index, line in enumerate(normalized, start=1):
        session.add(JournalLine(
            organization_id=organization_id,
            journal_entry_id=entry.id,
            account_id=line["account_id"],
            line_number=index,
            description=line["description"],
            debit=line["debit"],
            credit=line["credit"],
        ))
    await session.flush()
    return entry


async def post_journal_entry(session: AsyncSession, entry: JournalEntry, user_id: UUID) -> JournalEntry:
    if entry.status != "draft":
        raise HTTPException(409, "Only draft journal entries can be posted")
    if entry.total_debit != entry.total_credit:
        raise HTTPException(422, "Journal entry is not balanced")
    await ensure_period_open(session, entry.organization_id, entry.entry_date)
    entry.status = "posted"
    entry.posted_by = user_id
    entry.posted_at = datetime.now(UTC)
    return entry


async def reverse_journal_entry(
    session: AsyncSession, entry: JournalEntry, user_id: UUID, reversal_date: date | None = None
) -> JournalEntry:
    if entry.status != "posted":
        raise HTTPException(409, "Only posted journal entries can be reversed")
    lines = list(
        (
            await session.scalars(
                select(JournalLine).where(JournalLine.journal_entry_id == entry.id)
            )
        ).all()
    )
    reversed_lines = [
        {
            "account_id": line.account_id,
            "description": f"Reversal: {line.description}" if line.description else None,
            "debit": line.credit,
            "credit": line.debit,
        }
        for line in lines
    ]
    reversal = await create_journal_entry(
        session,
        organization_id=entry.organization_id,
        branch_id=entry.branch_id,
        entry_date=reversal_date or date.today(),
        journal_type="reversal",
        description=f"Reversal of journal entry {entry.number}",
        reference=entry.number,
        currency=entry.currency,
        idempotency_key=f"reversal:{entry.id}",
        lines=reversed_lines,
        created_by=user_id,
        status="posted",
        source_type="journal_reversal",
        source_id=entry.id,
        attributes={"reverses": str(entry.id)},
    )
    reversal.reversal_of_id = entry.id
    entry.status = "reversed"
    entry.reversed_at = datetime.now(UTC)
    return reversal


async def seed_default_chart(session: AsyncSession, organization_id: UUID) -> dict:
    """Idempotently install a standard chart of accounts for an organization."""
    existing_codes = set(
        (
            await session.scalars(
                select(Account.code).where(Account.organization_id == organization_id)
            )
        ).all()
    )
    existing_category_codes = set(
        (
            await session.scalars(
                select(AccountCategory.code).where(AccountCategory.organization_id == organization_id)
            )
        ).all()
    )
    categories_created = 0
    for code, name in DEFAULT_CATEGORIES:
        if code not in existing_category_codes:
            session.add(AccountCategory(organization_id=organization_id, code=code, name=name))
            categories_created += 1
    await session.flush()
    category_by_type = {
        "asset": "100", "liability": "200", "equity": "300",
        "revenue": "400", "expense": "500",
    }
    category_rows = {
        row.code: row
        for row in (
            await session.scalars(
                select(AccountCategory).where(AccountCategory.organization_id == organization_id)
            )
        ).all()
    }
    accounts_by_code: dict[str, Account] = {}
    accounts_created = 0
    for code, name, account_type, parent_code, system_role in DEFAULT_ACCOUNTS:
        if code in existing_codes:
            existing = await session.scalar(
                select(Account).where(Account.organization_id == organization_id, Account.code == code)
            )
            if existing is not None:
                accounts_by_code[code] = existing
            continue
        parent = accounts_by_code.get(parent_code) if parent_code else None
        account = Account(
            organization_id=organization_id,
            code=code,
            name=name,
            account_type=account_type,
            normal_balance=normal_balance_for(account_type),
            category_id=category_rows[category_by_type[account_type]].id,
            parent_id=parent.id if parent else None,
            system_role=system_role,
            allow_posting=True,
            is_active=True,
            is_system=True,
        )
        session.add(account)
        await session.flush()
        accounts_by_code[code] = account
        accounts_created += 1

    parent_codes = {parent for _, _, _, parent, _ in DEFAULT_ACCOUNTS if parent}
    for parent_code in parent_codes:
        account = accounts_by_code.get(parent_code)
        if account is not None:
            account.allow_posting = False
    await session.flush()
    total = await session.scalar(
        select(func.count()).select_from(Account).where(Account.organization_id == organization_id)
    )
    return {
        "categories_created": categories_created,
        "accounts_created": accounts_created,
        "total_accounts": int(total or 0),
    }


async def _movement_totals(
    session: AsyncSession,
    *,
    organization_id: UUID,
    date_from: date | None,
    date_to: date | None,
    branch_id: UUID | None = None,
) -> dict[UUID, tuple[Decimal, Decimal]]:
    query = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status.in_(POSTED_STATES),
        )
        .group_by(JournalLine.account_id)
    )
    if date_from is not None:
        query = query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        query = query.where(JournalEntry.entry_date <= date_to)
    if branch_id is not None:
        query = query.where(JournalEntry.branch_id == branch_id)
    rows = (await session.execute(query)).all()
    return {row[0]: (money(row[1]), money(row[2])) for row in rows}


async def _accounts(session: AsyncSession, organization_id: UUID) -> list[Account]:
    return list(
        (
            await session.scalars(
                select(Account)
                .where(Account.organization_id == organization_id)
                .order_by(Account.code)
            )
        ).all()
    )


def _include_opening(account: Account, date_from: date | None, date_to: date | None) -> bool:
    if date_from is not None or account.opening_balance == 0:
        return False
    return account.opening_balance_date is None or date_to is None or account.opening_balance_date <= date_to


def _net_debit(account: Account, movement: tuple[Decimal, Decimal], include_opening: bool) -> Decimal:
    debit, credit = movement
    value = debit - credit
    if include_opening:
        value += _signed_opening(account)
    return money(value)


async def trial_balance(
    session: AsyncSession,
    *,
    organization_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
) -> dict:
    accounts = await _accounts(session, organization_id)
    movements = await _movement_totals(
        session, organization_id=organization_id, date_from=date_from, date_to=date_to, branch_id=branch_id
    )
    rows = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for account in accounts:
        movement = movements.get(account.id, (Decimal("0"), Decimal("0")))
        include_opening = _include_opening(account, date_from, date_to)
        net = _net_debit(account, movement, include_opening)
        if net == 0 and not include_opening and movement == (Decimal("0"), Decimal("0")):
            continue
        debit_balance = net if net > 0 else Decimal("0")
        credit_balance = -net if net < 0 else Decimal("0")
        total_debit += debit_balance
        total_credit += credit_balance
        rows.append({
            "account_id": account.id,
            "code": account.code,
            "name": account.name,
            "account_type": account.account_type,
            "normal_balance": account.normal_balance,
            "opening_balance": account.opening_balance if include_opening else Decimal("0"),
            "debit": debit_balance,
            "credit": credit_balance,
            "balance": net,
        })
    return {
        "rows": rows,
        "total_debit": money(total_debit),
        "total_credit": money(total_credit),
        "balanced": money(total_debit) == money(total_credit),
        "date_from": date_from,
        "date_to": date_to,
    }


async def ledger(
    session: AsyncSession,
    *,
    organization_id: UUID,
    account_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict:
    account = await get_account(session, organization_id, account_id)
    opening_query = (
        select(
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalLine.organization_id == organization_id,
            JournalLine.account_id == account_id,
            JournalEntry.status.in_(POSTED_STATES),
        )
    )
    if date_from is not None:
        opening_query = opening_query.where(JournalEntry.entry_date < date_from)
        pre_debit, pre_credit = (await session.execute(opening_query)).one()
        opening = money(Decimal(pre_debit) - Decimal(pre_credit))
    else:
        opening = Decimal("0")
    if account.opening_balance and (
        account.opening_balance_date is None or date_to is None or account.opening_balance_date <= date_to
    ):
        opening = money(opening + _signed_opening(account))

    query = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalLine.organization_id == organization_id,
            JournalLine.account_id == account_id,
            JournalEntry.status.in_(POSTED_STATES),
        )
        .order_by(JournalEntry.entry_date, JournalEntry.number, JournalLine.line_number)
    )
    if date_from is not None:
        query = query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        query = query.where(JournalEntry.entry_date <= date_to)
    running = opening
    rows = []
    for line, entry in (await session.execute(query)).all():
        running = money(running + line.debit - line.credit)
        rows.append({
            "entry_id": entry.id,
            "number": entry.number,
            "entry_date": entry.entry_date,
            "reference": entry.reference,
            "description": line.description or entry.description,
            "debit": line.debit,
            "credit": line.credit,
            "balance": running,
        })
    return {
        "account": account,
        "opening_balance": opening,
        "rows": rows,
        "closing_balance": running,
        "date_from": date_from,
        "date_to": date_to,
    }


async def profit_and_loss(
    session: AsyncSession,
    *,
    organization_id: UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: UUID | None = None,
) -> dict:
    accounts = await _accounts(session, organization_id)
    movements = await _movement_totals(
        session, organization_id=organization_id, date_from=date_from, date_to=date_to, branch_id=branch_id
    )
    revenue_rows = []
    expense_rows = []
    total_revenue = Decimal("0")
    total_expense = Decimal("0")
    for account in accounts:
        if account.account_type not in {"revenue", "expense"}:
            continue
        debit, credit = movements.get(account.id, (Decimal("0"), Decimal("0")))
        if debit == 0 and credit == 0:
            continue
        amount = (credit - debit) if account.account_type == "revenue" else (debit - credit)
        amount = money(amount)
        row = {"account_id": account.id, "code": account.code, "name": account.name, "amount": amount}
        if account.account_type == "revenue":
            revenue_rows.append(row)
            total_revenue += amount
        else:
            expense_rows.append(row)
            total_expense += amount
    return {
        "revenue": revenue_rows,
        "expenses": expense_rows,
        "total_revenue": money(total_revenue),
        "total_expenses": money(total_expense),
        "net_profit": money(total_revenue - total_expense),
        "date_from": date_from,
        "date_to": date_to,
    }


async def balance_sheet(
    session: AsyncSession,
    *,
    organization_id: UUID,
    as_of: date | None = None,
    branch_id: UUID | None = None,
) -> dict:
    accounts = await _accounts(session, organization_id)
    movements = await _movement_totals(
        session, organization_id=organization_id, date_from=None, date_to=as_of, branch_id=branch_id
    )
    sections: dict[str, list] = {"asset": [], "liability": [], "equity": []}
    totals = {"asset": Decimal("0"), "liability": Decimal("0"), "equity": Decimal("0")}
    revenue_total = Decimal("0")
    expense_total = Decimal("0")
    for account in accounts:
        debit, credit = movements.get(account.id, (Decimal("0"), Decimal("0")))
        include_opening = _include_opening(account, None, as_of)
        net_debit = _net_debit(account, (debit, credit), include_opening)
        if account.account_type in sections:
            amount = net_debit if account.account_type == "asset" else -net_debit
            amount = money(amount)
            if amount == 0 and not include_opening:
                continue
            sections[account.account_type].append({
                "account_id": account.id, "code": account.code, "name": account.name, "amount": amount,
            })
            totals[account.account_type] += amount
        elif account.account_type == "revenue":
            revenue_total += credit - debit
        elif account.account_type == "expense":
            expense_total += debit - credit
    net_income = money(revenue_total - expense_total)
    sections["equity"].append({
        "account_id": None, "code": "—", "name": "Current earnings", "amount": net_income,
    })
    totals["equity"] += net_income
    return {
        "assets": sections["asset"],
        "liabilities": sections["liability"],
        "equity": sections["equity"],
        "total_assets": money(totals["asset"]),
        "total_liabilities": money(totals["liability"]),
        "total_equity": money(totals["equity"]),
        "net_income": net_income,
        "as_of": as_of,
        "balanced": money(totals["asset"]) == money(totals["liability"] + totals["equity"]),
    }


async def accounting_summary(session: AsyncSession, *, organization_id: UUID) -> dict:
    accounts = await _accounts(session, organization_id)
    journal_count = await session.scalar(
        select(func.count()).select_from(JournalEntry).where(JournalEntry.organization_id == organization_id)
    )
    draft_count = await session.scalar(
        select(func.count()).select_from(JournalEntry).where(
            JournalEntry.organization_id == organization_id, JournalEntry.status == "draft"
        )
    )
    today = date.today()
    month_start = today.replace(day=1)
    balance = await balance_sheet(session, organization_id=organization_id, as_of=today)
    pnl = await profit_and_loss(session, organization_id=organization_id, date_from=month_start, date_to=today)
    return {
        "accounts": len(accounts),
        "active_accounts": sum(1 for account in accounts if account.is_active),
        "journal_entries": int(journal_count or 0),
        "draft_entries": int(draft_count or 0),
        "total_assets": balance["total_assets"],
        "total_liabilities": balance["total_liabilities"],
        "total_equity": balance["total_equity"],
        "month_revenue": pnl["total_revenue"],
        "month_expenses": pnl["total_expenses"],
        "month_net_profit": pnl["net_profit"],
        "currency": await session.scalar(
            select(Organization.currency).where(Organization.id == organization_id)
        ),
    }


# ---- Source-document integration ------------------------------------------------

async def _ensure_source_entry(
    session: AsyncSession,
    *,
    organization_id: UUID,
    branch_id: UUID | None,
    source_type: str,
    source_id: UUID,
    journal_type: str,
    entry_date: date,
    description: str,
    currency: str,
    lines: list[dict],
    user_id: UUID | None,
    reference: str | None = None,
) -> JournalEntry | None:
    existing = await session.scalar(
        select(JournalEntry.id).where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.source_type == source_type,
            JournalEntry.source_id == source_id,
            JournalEntry.journal_type == journal_type,
        )
    )
    if existing is not None or not lines:
        return None
    try:
        return await create_journal_entry(
            session,
            organization_id=organization_id,
            branch_id=branch_id,
            entry_date=entry_date,
            journal_type=journal_type,
            description=description,
            reference=reference,
            currency=currency,
            idempotency_key=f"{source_type}:{source_id}:{journal_type}",
            lines=lines,
            created_by=user_id,
            status="posted",
            source_type=source_type,
            source_id=source_id,
            attributes={"system_generated": True},
        )
    except HTTPException:
        # Accounting configuration is optional; source modules must keep working without it.
        return None


def _payment_account_role(method: str | None) -> str:
    return "cash" if (method or "").lower() == "cash" else "bank"


async def auto_post_sales_invoice(session: AsyncSession, invoice, user_id: UUID | None) -> JournalEntry | None:
    receivable = await get_account_by_role(session, invoice.organization_id, "accounts_receivable")
    revenue = await get_account_by_role(session, invoice.organization_id, "sales_revenue")
    tax = await get_account_by_role(session, invoice.organization_id, "tax_payable")
    if receivable is None or revenue is None:
        return None
    tax_amount = money(invoice.tax_total or 0)
    if tax_amount > 0 and tax is None:
        return None
    revenue_amount = money(Decimal(invoice.grand_total) - tax_amount)
    lines = [
        {"account_id": receivable.id, "debit": invoice.grand_total, "credit": 0, "description": f"Invoice {invoice.number}"},
        {"account_id": revenue.id, "debit": 0, "credit": revenue_amount, "description": f"Invoice {invoice.number}"},
    ]
    if tax_amount > 0:
        lines.append({"account_id": tax.id, "debit": 0, "credit": tax_amount, "description": f"Tax on {invoice.number}"})
    return await _ensure_source_entry(
        session, organization_id=invoice.organization_id, branch_id=invoice.branch_id,
        source_type="sales_invoice", source_id=invoice.id, journal_type="sales_invoice",
        entry_date=invoice.issue_date, description=f"Sales invoice {invoice.number}",
        currency=invoice.currency, lines=lines, user_id=user_id, reference=invoice.number,
    )


async def auto_post_customer_payment(session: AsyncSession, payment, user_id: UUID | None) -> JournalEntry | None:
    receivable = await get_account_by_role(session, payment.organization_id, "accounts_receivable")
    cash = await get_account_by_role(session, payment.organization_id, _payment_account_role(payment.method))
    if cash is None:
        cash = await get_account_by_role(session, payment.organization_id, "cash")
    if receivable is None or cash is None:
        return None
    return await _ensure_source_entry(
        session, organization_id=payment.organization_id, branch_id=payment.branch_id,
        source_type="customer_payment", source_id=payment.id, journal_type="customer_payment",
        entry_date=payment.payment_date, description=f"Customer payment {payment.number}",
        currency=payment.currency,
        lines=[
            {"account_id": cash.id, "debit": payment.amount, "credit": 0, "description": f"Payment {payment.number}"},
            {"account_id": receivable.id, "debit": 0, "credit": payment.amount, "description": f"Payment {payment.number}"},
        ],
        user_id=user_id, reference=payment.reference or payment.number,
    )


async def auto_post_supplier_bill(session: AsyncSession, bill, user_id: UUID | None) -> JournalEntry | None:
    payable = await get_account_by_role(session, bill.organization_id, "accounts_payable")
    purchases = await get_account_by_role(session, bill.organization_id, "purchases")
    tax = await get_account_by_role(session, bill.organization_id, "tax_receivable")
    if payable is None or purchases is None:
        return None
    tax_amount = money(bill.tax_total or 0)
    if tax_amount > 0 and tax is None:
        return None
    net_amount = money(Decimal(bill.grand_total) - tax_amount)
    lines = [
        {"account_id": purchases.id, "debit": net_amount, "credit": 0, "description": f"Bill {bill.number}"},
        {"account_id": payable.id, "debit": 0, "credit": bill.grand_total, "description": f"Bill {bill.number}"},
    ]
    if tax_amount > 0:
        lines.append({"account_id": tax.id, "debit": tax_amount, "credit": 0, "description": f"Tax on {bill.number}"})
    return await _ensure_source_entry(
        session, organization_id=bill.organization_id, branch_id=bill.branch_id,
        source_type="supplier_bill", source_id=bill.id, journal_type="supplier_bill",
        entry_date=bill.supplier_invoice_date, description=f"Supplier bill {bill.number}",
        currency=bill.currency, lines=lines, user_id=user_id, reference=bill.supplier_invoice_number,
    )


async def auto_post_supplier_payment(
    session: AsyncSession, payment, allocated_amount: Decimal, user_id: UUID | None
) -> JournalEntry | None:
    payable = await get_account_by_role(session, payment.organization_id, "accounts_payable")
    cash = await get_account_by_role(session, payment.organization_id, _payment_account_role(payment.payment_method))
    if cash is None:
        cash = await get_account_by_role(session, payment.organization_id, "cash")
    if payable is None or cash is None:
        return None
    amount = money(allocated_amount)
    if amount <= 0:
        return None
    return await _ensure_source_entry(
        session, organization_id=payment.organization_id, branch_id=payment.branch_id,
        source_type="supplier_payment", source_id=payment.id, journal_type="supplier_payment",
        entry_date=payment.payment_date, description=f"Supplier payment {payment.number}",
        currency=payment.currency,
        lines=[
            {"account_id": payable.id, "debit": amount, "credit": 0, "description": f"Payment {payment.number}"},
            {"account_id": cash.id, "debit": 0, "credit": amount, "description": f"Payment {payment.number}"},
        ],
        user_id=user_id, reference=payment.reference or payment.number,
    )


# ---- Receivables and payables ----------------------------------------------------

AGING_BUCKETS = ("current", "1-30", "31-60", "61-90", "90+")


def _aging_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "1-30"
    if days_overdue <= 60:
        return "31-60"
    if days_overdue <= 90:
        return "61-90"
    return "90+"


async def _invoice_balances(session: AsyncSession, invoice: Invoice) -> tuple[Decimal, Decimal, Decimal]:
    allocated = await session.scalar(
        select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
            PaymentAllocation.organization_id == invoice.organization_id,
            PaymentAllocation.invoice_id == invoice.id,
            PaymentAllocation.status == "active",
        )
    ) or Decimal("0")
    direct_refunds = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(
            Refund.organization_id == invoice.organization_id,
            Refund.invoice_id == invoice.id,
            Refund.credit_note_id.is_(None),
        )
    ) or Decimal("0")
    credits = await session.scalar(
        select(func.coalesce(func.sum(CreditNote.amount), 0)).where(
            CreditNote.organization_id == invoice.organization_id,
            CreditNote.invoice_id == invoice.id,
            CreditNote.status == "issued",
        )
    ) or Decimal("0")
    paid = max(Decimal("0"), Decimal(allocated) - Decimal(direct_refunds))
    outstanding = max(Decimal("0"), Decimal(invoice.grand_total) - paid - Decimal(credits))
    return money(paid), money(credits), money(outstanding)


async def receivable_aging(
    session: AsyncSession,
    *,
    organization_id: UUID,
    as_of: date | None = None,
    customer_id: UUID | None = None,
    branch_id: UUID | None = None,
) -> dict:
    as_of = as_of or date.today()
    query = select(Invoice).where(
        Invoice.organization_id == organization_id,
        Invoice.status.in_(("issued", "partially_paid", "overdue")),
        Invoice.issue_date <= as_of,
    )
    if customer_id is not None:
        query = query.where(Invoice.customer_id == customer_id)
    if branch_id is not None:
        query = query.where(Invoice.branch_id == branch_id)
    invoices = list((await session.scalars(query.order_by(Invoice.due_date, Invoice.issue_date))).all())
    rows: list[dict] = []
    bucket_totals = {bucket: Decimal("0") for bucket in AGING_BUCKETS}
    customer_totals: dict[UUID, dict] = {}
    for invoice in invoices:
        paid, credits, outstanding = await _invoice_balances(session, invoice)
        if outstanding <= 0:
            continue
        base_date = invoice.due_date or invoice.issue_date
        days_overdue = (as_of - base_date).days
        bucket = _aging_bucket(days_overdue)
        bucket_totals[bucket] = money(bucket_totals[bucket] + outstanding)
        row = {
            "invoice_id": invoice.id,
            "number": invoice.number,
            "customer_id": invoice.customer_id,
            "customer_name": invoice.customer_name_snapshot,
            "issue_date": invoice.issue_date,
            "due_date": invoice.due_date,
            "status": invoice.status,
            "currency": invoice.currency,
            "branch_id": invoice.branch_id,
            "invoice_total": money(invoice.grand_total),
            "paid_amount": paid,
            "credited_amount": credits,
            "outstanding": outstanding,
            "days_overdue": max(0, days_overdue),
            "bucket": bucket,
        }
        rows.append(row)
        summary = customer_totals.setdefault(invoice.customer_id, {
            "customer_id": invoice.customer_id,
            "customer_name": invoice.customer_name_snapshot,
            "currency": invoice.currency,
            "outstanding": Decimal("0"),
            "invoice_count": 0,
            "buckets": {key: Decimal("0") for key in AGING_BUCKETS},
        })
        summary["outstanding"] = money(summary["outstanding"] + outstanding)
        summary["invoice_count"] += 1
        summary["buckets"][bucket] = money(summary["buckets"][bucket] + outstanding)
    total = money(sum(bucket_totals.values(), Decimal("0")))
    return {
        "as_of": as_of,
        "rows": rows,
        "bucket_totals": bucket_totals,
        "customers": sorted(customer_totals.values(), key=lambda row: row["outstanding"], reverse=True),
        "total_outstanding": total,
    }


async def payable_aging(
    session: AsyncSession,
    *,
    organization_id: UUID,
    as_of: date | None = None,
    supplier_id: UUID | None = None,
    branch_id: UUID | None = None,
) -> dict:
    as_of = as_of or date.today()
    query = select(SupplierBill).where(
        SupplierBill.organization_id == organization_id,
        SupplierBill.status.in_(("posted", "partially_paid", "overdue")),
        SupplierBill.supplier_invoice_date <= as_of,
    )
    if supplier_id is not None:
        query = query.where(SupplierBill.supplier_id == supplier_id)
    if branch_id is not None:
        query = query.where(SupplierBill.branch_id == branch_id)
    bills = list((await session.scalars(query.order_by(SupplierBill.due_date, SupplierBill.supplier_invoice_date))).all())
    supplier_names = {
        row.id: row.company_name
        for row in (
            await session.scalars(
                select(Supplier).where(
                    Supplier.organization_id == organization_id,
                    Supplier.id.in_({bill.supplier_id for bill in bills} or {UUID(int=0)}),
                )
            )
        ).all()
    }
    rows: list[dict] = []
    bucket_totals = {bucket: Decimal("0") for bucket in AGING_BUCKETS}
    supplier_totals: dict[UUID, dict] = {}
    for bill in bills:
        outstanding = money(max(Decimal("0"), Decimal(bill.grand_total) - Decimal(bill.paid_amount)))
        if outstanding <= 0:
            continue
        base_date = bill.due_date or bill.supplier_invoice_date
        days_overdue = (as_of - base_date).days
        bucket = _aging_bucket(days_overdue)
        bucket_totals[bucket] = money(bucket_totals[bucket] + outstanding)
        row = {
            "bill_id": bill.id,
            "number": bill.number,
            "supplier_invoice_number": bill.supplier_invoice_number,
            "supplier_id": bill.supplier_id,
            "supplier_name": supplier_names.get(bill.supplier_id),
            "issue_date": bill.supplier_invoice_date,
            "due_date": bill.due_date,
            "status": bill.status,
            "currency": bill.currency,
            "branch_id": bill.branch_id,
            "bill_total": money(bill.grand_total),
            "paid_amount": money(bill.paid_amount),
            "outstanding": outstanding,
            "days_overdue": max(0, days_overdue),
            "bucket": bucket,
        }
        rows.append(row)
        summary = supplier_totals.setdefault(bill.supplier_id, {
            "supplier_id": bill.supplier_id,
            "supplier_name": supplier_names.get(bill.supplier_id),
            "currency": bill.currency,
            "outstanding": Decimal("0"),
            "bill_count": 0,
            "buckets": {key: Decimal("0") for key in AGING_BUCKETS},
        })
        summary["outstanding"] = money(summary["outstanding"] + outstanding)
        summary["bill_count"] += 1
        summary["buckets"][bucket] = money(summary["buckets"][bucket] + outstanding)
    total = money(sum(bucket_totals.values(), Decimal("0")))
    return {
        "as_of": as_of,
        "rows": rows,
        "bucket_totals": bucket_totals,
        "suppliers": sorted(supplier_totals.values(), key=lambda row: row["outstanding"], reverse=True),
        "total_outstanding": total,
    }


async def customer_statement(
    session: AsyncSession, *, organization_id: UUID, customer_id: UUID,
    date_from: date | None = None, date_to: date | None = None,
) -> dict:
    customer = await session.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if customer is None:
        raise HTTPException(404, "Customer not found")
    query = select(Invoice).where(
        Invoice.organization_id == organization_id,
        Invoice.customer_id == customer_id,
        Invoice.status != "cancelled",
    )
    invoices = list((await session.scalars(query.order_by(Invoice.issue_date, Invoice.number))).all())
    entries: list[dict] = []
    for invoice in invoices:
        if date_to is not None and invoice.issue_date > date_to:
            continue
        if date_from is None or invoice.issue_date >= date_from:
            entries.append({
                "date": invoice.issue_date, "type": "invoice", "number": invoice.number,
                "description": f"Invoice {invoice.number}", "debit": money(invoice.grand_total),
                "credit": Decimal("0"), "currency": invoice.currency,
            })
        allocations = list((await session.scalars(
            select(PaymentAllocation).where(
                PaymentAllocation.organization_id == organization_id,
                PaymentAllocation.invoice_id == invoice.id,
                PaymentAllocation.status == "active",
            )
        )).all())
        for allocation in allocations:
            payment = await session.get(Payment, allocation.payment_id)
            if payment is None or payment.status == "reversed":
                continue
            if date_to is not None and payment.payment_date > date_to:
                continue
            if date_from is None or payment.payment_date >= date_from:
                entries.append({
                    "date": payment.payment_date, "type": "payment", "number": payment.number,
                    "description": f"Payment {payment.number}", "debit": Decimal("0"),
                    "credit": money(allocation.amount), "currency": payment.currency,
                })
        credits = list((await session.scalars(
            select(CreditNote).where(
                CreditNote.organization_id == organization_id,
                CreditNote.invoice_id == invoice.id,
                CreditNote.status == "issued",
            )
        )).all())
        for note in credits:
            note_date = note.created_at.date()
            if date_to is not None and note_date > date_to:
                continue
            if date_from is None or note_date >= date_from:
                entries.append({
                    "date": note_date, "type": "credit_note", "number": note.number,
                    "description": note.reason, "debit": Decimal("0"),
                    "credit": money(note.amount), "currency": note.currency,
                })
    entries.sort(key=lambda row: (row["date"], row["type"], row["number"]))
    running = Decimal("0")
    for row in entries:
        running = money(running + row["debit"] - row["credit"])
        row["balance"] = running
    name = customer.company_name or customer.full_name or customer.code
    return {
        "customer": {"id": customer.id, "name": name, "currency": customer.currency},
        "date_from": date_from, "date_to": date_to, "items": entries, "closing_balance": running,
    }


async def supplier_statement(
    session: AsyncSession, *, organization_id: UUID, supplier_id: UUID,
    date_from: date | None = None, date_to: date | None = None,
) -> dict:
    supplier = await session.scalar(
        select(Supplier).where(Supplier.id == supplier_id, Supplier.organization_id == organization_id)
    )
    if supplier is None:
        raise HTTPException(404, "Supplier not found")
    bills = list((await session.scalars(
        select(SupplierBill).where(
            SupplierBill.organization_id == organization_id,
            SupplierBill.supplier_id == supplier_id,
            SupplierBill.status != "draft",
            SupplierBill.status != "cancelled",
        ).order_by(SupplierBill.supplier_invoice_date, SupplierBill.number)
    )).all())
    entries: list[dict] = []
    for bill in bills:
        if date_to is not None and bill.supplier_invoice_date > date_to:
            continue
        if date_from is None or bill.supplier_invoice_date >= date_from:
            entries.append({
                "date": bill.supplier_invoice_date, "type": "bill", "number": bill.number,
                "description": f"Supplier bill {bill.number}", "debit": Decimal("0"),
                "credit": money(bill.grand_total), "currency": bill.currency,
            })
    payments = list((await session.scalars(
        select(SupplierPayment).where(
            SupplierPayment.organization_id == organization_id,
            SupplierPayment.supplier_id == supplier_id,
            SupplierPayment.status == "posted",
        ).order_by(SupplierPayment.payment_date, SupplierPayment.number)
    )).all())
    for payment in payments:
        if date_to is not None and payment.payment_date > date_to:
            continue
        if date_from is None or payment.payment_date >= date_from:
            entries.append({
                "date": payment.payment_date, "type": "payment", "number": payment.number,
                "description": f"Supplier payment {payment.number}",
                "debit": money(payment.amount), "credit": Decimal("0"), "currency": payment.currency,
            })
    entries.sort(key=lambda row: (row["date"], row["type"], row["number"]))
    running = Decimal("0")
    for row in entries:
        running = money(running + row["credit"] - row["debit"])
        row["balance"] = running
    return {
        "supplier": {"id": supplier.id, "name": supplier.company_name, "currency": supplier.currency},
        "date_from": date_from, "date_to": date_to, "items": entries, "closing_balance": running,
    }


# ---- Tax ------------------------------------------------------------------------

async def tax_summary(
    session: AsyncSession, *, organization_id: UUID, date_from: date | None = None,
    date_to: date | None = None, branch_id: UUID | None = None,
) -> dict:
    tax_accounts = list((await session.scalars(
        select(Account).where(
            Account.organization_id == organization_id,
            Account.system_role.in_(("tax_payable", "tax_receivable")),
        )
    )).all())
    account_ids = {account.id for account in tax_accounts}
    entries_query = (
        select(JournalLine.account_id, func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status.in_(POSTED_STATES),
            JournalLine.account_id.in_(account_ids or {UUID(int=0)}),
        )
        .group_by(JournalLine.account_id)
    )
    if date_from is not None:
        entries_query = entries_query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        entries_query = entries_query.where(JournalEntry.entry_date <= date_to)
    if branch_id is not None:
        entries_query = entries_query.where(JournalEntry.branch_id == branch_id)
    movement = {row[0]: (money(row[1]), money(row[2])) for row in (await session.execute(entries_query)).all()}
    rows = []
    total_collected = Decimal("0")
    total_paid = Decimal("0")
    for account in tax_accounts:
        debit, credit = movement.get(account.id, (Decimal("0"), Decimal("0")))
        collected = money(credit - debit) if account.system_role == "tax_payable" else Decimal("0")
        paid = money(debit - credit) if account.system_role == "tax_receivable" else Decimal("0")
        total_collected += collected
        total_paid += paid
        rows.append({
            "account_id": account.id, "code": account.code, "name": account.name,
            "role": account.system_role, "debit": debit, "credit": credit,
            "tax_collected": collected, "tax_paid": paid,
        })
    sales_query = (
        select(InvoiceItem.tax_rate, func.coalesce(func.sum(InvoiceItem.tax_amount), 0), func.coalesce(func.sum(InvoiceItem.line_subtotal), 0))
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(
            Invoice.organization_id == organization_id,
            Invoice.status.in_(("issued", "partially_paid", "paid", "overdue")),
        )
        .group_by(InvoiceItem.tax_rate)
    )
    if date_from is not None:
        sales_query = sales_query.where(Invoice.issue_date >= date_from)
    if date_to is not None:
        sales_query = sales_query.where(Invoice.issue_date <= date_to)
    if branch_id is not None:
        sales_query = sales_query.where(Invoice.branch_id == branch_id)
    sales_by_rate = [
        {"rate": row[0], "tax": money(row[1]), "taxable": money(row[2])}
        for row in (await session.execute(sales_query)).all()
    ]
    purchase_query = (
        select(SupplierBillItem.tax_rate, func.coalesce(func.sum(SupplierBillItem.tax_amount), 0), func.coalesce(func.sum(SupplierBillItem.line_total), 0))
        .join(SupplierBill, SupplierBill.id == SupplierBillItem.supplier_bill_id)
        .where(
            SupplierBill.organization_id == organization_id,
            SupplierBill.status.in_(("posted", "partially_paid", "paid", "overdue")),
        )
        .group_by(SupplierBillItem.tax_rate)
    )
    if date_from is not None:
        purchase_query = purchase_query.where(SupplierBill.supplier_invoice_date >= date_from)
    if date_to is not None:
        purchase_query = purchase_query.where(SupplierBill.supplier_invoice_date <= date_to)
    if branch_id is not None:
        purchase_query = purchase_query.where(SupplierBill.branch_id == branch_id)
    purchase_by_rate = [
        {"rate": row[0], "tax": money(row[1]), "taxable": money(row[2])}
        for row in (await session.execute(purchase_query)).all()
    ]
    return {
        "rows": rows,
        "sales_by_rate": sales_by_rate,
        "purchase_by_rate": purchase_by_rate,
        "tax_collected": money(total_collected),
        "tax_paid": money(total_paid),
        "net_tax": money(total_collected - total_paid),
        "date_from": date_from,
        "date_to": date_to,
    }


# ---- Cash, bank, reconciliation, cash flow --------------------------------------

async def _account_balance(
    session: AsyncSession, *, organization_id: UUID, account: Account,
    date_to: date | None = None,
) -> Decimal:
    query = (
        select(
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalLine.organization_id == organization_id,
            JournalLine.account_id == account.id,
            JournalEntry.status.in_(POSTED_STATES),
        )
    )
    if date_to is not None:
        query = query.where(JournalEntry.entry_date <= date_to)
    debit, credit = (await session.execute(query)).one()
    value = money(Decimal(debit) - Decimal(credit))
    if account.opening_balance and (
        account.opening_balance_date is None or date_to is None or account.opening_balance_date <= date_to
    ):
        value = money(value + _signed_opening(account))
    return value


async def bank_summary(
    session: AsyncSession, *, organization_id: UUID, branch_id: UUID | None = None,
) -> dict:
    query = select(BankAccount).where(
        BankAccount.organization_id == organization_id,
    )
    if branch_id is not None:
        query = query.where(BankAccount.branch_id == branch_id)
    accounts = list((await session.scalars(query.order_by(BankAccount.name))).all())
    rows = []
    total_gl = Decimal("0")
    total_unreconciled = Decimal("0")
    for bank in accounts:
        account = await get_account(session, organization_id, bank.account_id)
        gl_balance = await _account_balance(session, organization_id=organization_id, account=account)
        unreconciled = list((await session.scalars(
            select(BankStatementLine).where(
                BankStatementLine.organization_id == organization_id,
                BankStatementLine.bank_account_id == bank.id,
                BankStatementLine.status == "unreconciled",
            )
        )).all())
        unreconciled_amount = money(sum((line.amount for line in unreconciled), Decimal("0")))
        total_gl += gl_balance
        total_unreconciled += unreconciled_amount
        rows.append({
            "id": bank.id, "name": bank.name, "bank_name": bank.bank_name,
            "account_number": bank.account_number, "currency": bank.currency,
            "account_id": account.id, "account_code": account.code,
            "gl_balance": gl_balance, "unreconciled_count": len(unreconciled),
            "unreconciled_amount": unreconciled_amount, "is_active": bank.is_active,
            "branch_id": bank.branch_id,
        })
    return {
        "accounts": rows,
        "total_gl_balance": money(total_gl),
        "total_unreconciled": money(total_unreconciled),
    }


async def _entry_cash_amount(
    session: AsyncSession, *, organization_id: UUID, entry_id: UUID, account_id: UUID,
) -> Decimal:
    value = await session.scalar(
        select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).where(
            JournalLine.organization_id == organization_id,
            JournalLine.journal_entry_id == entry_id,
            JournalLine.account_id == account_id,
        )
    )
    return money(value or 0)


async def reconciliation_candidates(
    session: AsyncSession, *, organization_id: UUID, statement_line: BankStatementLine,
) -> list[dict]:
    bank = await session.scalar(
        select(BankAccount).where(
            BankAccount.id == statement_line.bank_account_id,
            BankAccount.organization_id == organization_id,
        )
    )
    if bank is None:
        raise HTTPException(404, "Bank account not found")
    matched = set((await session.scalars(
        select(BankStatementLine.matched_journal_entry_id).where(
            BankStatementLine.organization_id == organization_id,
            BankStatementLine.bank_account_id == bank.id,
            BankStatementLine.matched_journal_entry_id.is_not(None),
        )
    )).all())
    candidate_entries = list((await session.scalars(
        select(JournalEntry)
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status.in_(POSTED_STATES),
            JournalLine.account_id == bank.account_id,
            JournalEntry.entry_date >= date.fromordinal(statement_line.statement_date.toordinal() - 14),
            JournalEntry.entry_date <= date.fromordinal(statement_line.statement_date.toordinal() + 14),
        )
        .distinct()
    )).all())
    rows = []
    for entry in candidate_entries:
        if entry.id in matched:
            continue
        amount = await _entry_cash_amount(
            session, organization_id=organization_id, entry_id=entry.id, account_id=bank.account_id
        )
        if amount == money(statement_line.amount):
            rows.append({
                "entry_id": entry.id, "number": entry.number, "entry_date": entry.entry_date,
                "description": entry.description, "reference": entry.reference,
                "amount": amount, "journal_type": entry.journal_type,
            })
    return rows


async def match_statement_line(
    session: AsyncSession, *, organization_id: UUID, statement_line: BankStatementLine,
    journal_entry_id: UUID, user_id: UUID,
) -> BankStatementLine:
    if statement_line.status == "reconciled":
        raise HTTPException(409, "Statement line is already reconciled")
    bank = await session.scalar(
        select(BankAccount).where(
            BankAccount.id == statement_line.bank_account_id,
            BankAccount.organization_id == organization_id,
        ).with_for_update()
    )
    if bank is None:
        raise HTTPException(404, "Bank account not found")
    entry = await session.scalar(
        select(JournalEntry).where(
            JournalEntry.id == journal_entry_id, JournalEntry.organization_id == organization_id
        )
    )
    if entry is None or entry.status not in POSTED_STATES:
        raise HTTPException(422, "A posted journal entry is required for reconciliation")
    amount = await _entry_cash_amount(
        session, organization_id=organization_id, entry_id=entry.id, account_id=bank.account_id
    )
    if amount != money(statement_line.amount):
        raise HTTPException(422, "Statement line amount does not match the journal cash movement")
    duplicate = await session.scalar(
        select(BankStatementLine.id).where(
            BankStatementLine.organization_id == organization_id,
            BankStatementLine.bank_account_id == bank.id,
            BankStatementLine.matched_journal_entry_id == entry.id,
            BankStatementLine.id != statement_line.id,
        )
    )
    if duplicate is not None:
        raise HTTPException(409, "Journal entry is already reconciled to another statement line")
    statement_line.status = "reconciled"
    statement_line.matched_journal_entry_id = entry.id
    statement_line.reconciled_at = datetime.now(UTC)
    statement_line.reconciled_by = user_id
    return statement_line


async def cash_flow(
    session: AsyncSession, *, organization_id: UUID, date_from: date | None = None,
    date_to: date | None = None, branch_id: UUID | None = None,
) -> dict:
    accounts = await _accounts(session, organization_id)
    account_map = {account.id: account for account in accounts}
    cash_accounts = [
        account for account in accounts
        if account.system_role in ("cash", "bank") or account.account_type == "asset" and account.system_role == "bank"
    ]
    cash_ids = {account.id for account in cash_accounts}
    opening = Decimal("0")
    for account in cash_accounts:
        opening += _net_debit(
            account,
            (
                await _movement_totals(
                    session, organization_id=organization_id, date_from=None,
                    date_to=date.fromordinal(date_from.toordinal() - 1) if date_from else None,
                    branch_id=branch_id,
                )
            ).get(account.id, (Decimal("0"), Decimal("0"))),
            _include_opening(account, None, date_from),
        )
    entry_query = (
        select(JournalEntry)
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status.in_(POSTED_STATES),
            JournalLine.account_id.in_(cash_ids or {UUID(int=0)}),
        )
        .distinct()
    )
    if date_from is not None:
        entry_query = entry_query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        entry_query = entry_query.where(JournalEntry.entry_date <= date_to)
    if branch_id is not None:
        entry_query = entry_query.where(JournalEntry.branch_id == branch_id)
    entries = list((await session.scalars(entry_query.order_by(JournalEntry.entry_date, JournalEntry.number))).all())
    categories: dict[str, dict] = {
        key: {"category": key, "items": {}, "total": Decimal("0")}
        for key in ("operating", "investing", "financing")
    }
    net_change = Decimal("0")
    for entry in entries:
        lines = list((await session.scalars(
            select(JournalLine).where(JournalLine.journal_entry_id == entry.id)
        )).all())
        cash_delta = money(sum(
            (line.debit - line.credit for line in lines if line.account_id in cash_ids), Decimal("0")
        ))
        if cash_delta == 0:
            continue
        net_change += cash_delta
        counterparts = [line for line in lines if line.account_id not in cash_ids]
        for line in counterparts:
            account = account_map.get(line.account_id)
            if account is None:
                continue
            category = str((account.attributes or {}).get("cash_flow_category") or "").lower()
            if category not in categories:
                if account.account_type == "equity":
                    category = "financing"
                elif account.code.startswith("15"):
                    category = "investing"
                else:
                    category = "operating"
            amount = money(line.credit - line.debit)
            item_key = (category, account.code, account.name)
            item = categories[category]["items"].get(item_key)
            if item is None:
                item = {
                    "code": account.code, "name": account.name,
                    "account_type": account.account_type, "amount": Decimal("0"),
                }
                categories[category]["items"][item_key] = item
            item["amount"] = money(item["amount"] + amount)
            categories[category]["total"] = money(categories[category]["total"] + amount)
    section_rows = []
    for key in ("operating", "investing", "financing"):
        section = categories[key]
        section_rows.append({
            "category": key,
            "items": sorted(section["items"].values(), key=lambda row: row["code"]),
            "total": money(section["total"]),
        })
    closing = money(opening + net_change)
    return {
        "opening_cash": money(opening),
        "net_change": money(net_change),
        "closing_cash": closing,
        "sections": section_rows,
        "date_from": date_from,
        "date_to": date_to,
    }


async def journal_report(
    session: AsyncSession, *, organization_id: UUID, date_from: date | None = None,
    date_to: date | None = None, journal_type: str | None = None,
    status: str | None = None, branch_id: UUID | None = None,
    offset: int = 0, limit: int = 100,
) -> dict:
    query = select(JournalEntry).where(JournalEntry.organization_id == organization_id)
    if date_from is not None:
        query = query.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        query = query.where(JournalEntry.entry_date <= date_to)
    if journal_type:
        query = query.where(JournalEntry.journal_type == journal_type)
    if status:
        query = query.where(JournalEntry.status == status)
    if branch_id is not None:
        query = query.where(JournalEntry.branch_id == branch_id)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    entries = list((await session.scalars(
        query.order_by(JournalEntry.entry_date.desc(), JournalEntry.number.desc()).offset(offset).limit(limit)
    )).all())
    by_type: dict[str, dict] = {}
    for entry in entries:
        row = by_type.setdefault(entry.journal_type, {"journal_type": entry.journal_type, "count": 0, "debit": Decimal("0"), "credit": Decimal("0")})
        row["count"] += 1
        row["debit"] = money(row["debit"] + entry.total_debit)
        row["credit"] = money(row["credit"] + entry.total_credit)
    return {
        "items": entries,
        "total": int(total),
        "offset": offset,
        "limit": limit,
        "by_type": sorted(by_type.values(), key=lambda row: row["journal_type"]),
    }


async def financial_year_options(session: AsyncSession, organization_id: UUID) -> list[FinancialYear]:
    return list((await session.scalars(
        select(FinancialYear).where(FinancialYear.organization_id == organization_id)
        .order_by(FinancialYear.start_date.desc())
    )).all())
