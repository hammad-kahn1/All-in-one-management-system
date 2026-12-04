"""Pydantic contracts for the accounting and finance module."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

ACCOUNT_TYPES = {"asset", "liability", "equity", "revenue", "expense"}
NORMAL_BALANCES = {"debit", "credit"}
SYSTEM_ROLES = {
    "accounts_receivable", "accounts_payable", "cash", "bank", "sales_revenue",
    "tax_payable", "tax_receivable", "inventory", "cost_of_goods_sold", "purchases",
    "general_expense", "retained_earnings", "opening_balance_equity", "payroll_expense", "payroll_payable", "payroll_deductions_payable",
}


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AccountCategoryInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool = True


class AccountCategoryUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None


class AccountInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=160)
    account_type: str
    normal_balance: str | None = None
    category_id: UUID | None = None
    parent_id: UUID | None = None
    system_role: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    opening_balance_date: date | None = None
    allow_posting: bool = True
    is_active: bool = True
    description: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_account(self):
        if self.account_type not in ACCOUNT_TYPES:
            raise ValueError("Account type must be asset, liability, equity, revenue, or expense")
        if self.normal_balance is not None and self.normal_balance not in NORMAL_BALANCES:
            raise ValueError("Normal balance must be debit or credit")
        if self.system_role is not None and self.system_role not in SYSTEM_ROLES:
            raise ValueError("Unknown accounting system role")
        if self.system_role is not None and not self.allow_posting:
            raise ValueError("A mapped system account must allow posting")
        return self


class AccountUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    account_type: str | None = None
    normal_balance: str | None = None
    category_id: UUID | None = None
    parent_id: UUID | None = None
    system_role: str | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    opening_balance_date: date | None = None
    allow_posting: bool | None = None
    is_active: bool | None = None
    description: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_account(self):
        if self.account_type is not None and self.account_type not in ACCOUNT_TYPES:
            raise ValueError("Account type must be asset, liability, equity, revenue, or expense")
        if self.normal_balance is not None and self.normal_balance not in NORMAL_BALANCES:
            raise ValueError("Normal balance must be debit or credit")
        if self.system_role is not None and self.system_role not in SYSTEM_ROLES:
            raise ValueError("Unknown accounting system role")
        return self


class JournalLineInput(BaseModel):
    account_id: UUID
    description: str | None = Field(default=None, max_length=500)
    debit: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    credit: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)

    @model_validator(mode="after")
    def validate_one_side(self):
        if self.debit > 0 and self.credit > 0:
            raise ValueError("A journal line cannot contain both a debit and a credit")
        if self.debit == 0 and self.credit == 0:
            raise ValueError("A journal line must contain a debit or a credit")
        return self


class JournalEntryInput(BaseModel):
    entry_date: date | None = None
    branch_id: UUID | None = None
    journal_type: str = Field(default="manual", min_length=1, max_length=32)
    description: str | None = Field(default=None, max_length=10000)
    reference: str | None = Field(default=None, max_length=120)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=120)
    post_immediately: bool = False
    lines: list[JournalLineInput] = Field(min_length=2, max_length=400)

    @model_validator(mode="after")
    def validate_balance(self):
        debit = sum((line.debit for line in self.lines), Decimal("0"))
        credit = sum((line.credit for line in self.lines), Decimal("0"))
        if debit.quantize(Decimal("0.01")) != credit.quantize(Decimal("0.01")):
            raise ValueError("Journal entry must balance: total debits must equal total credits")
        return self


class JournalEntryUpdate(JournalEntryInput):
    pass


class LedgerQuery(BaseModel):
    account_id: UUID
    date_from: date | None = None
    date_to: date | None = None


class ReportRange(BaseModel):
    date_from: date | None = None
    date_to: date | None = None


class FinancialYearInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    start_date: date
    end_date: date
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("Financial year end date cannot precede its start date")
        return self


class FinancialYearUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)


class AccountingPeriodInput(BaseModel):
    financial_year_id: UUID
    name: str = Field(min_length=1, max_length=80)
    start_date: date
    end_date: date
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("Accounting period end date cannot precede its start date")
        return self


class AccountingPeriodUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = Field(default=None, max_length=5000)


class TaxCategoryInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool = True


class TaxCategoryUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None


class TaxRateInput(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    rate: Decimal = Field(ge=0, le=100, max_digits=9, decimal_places=4)
    tax_category_id: UUID | None = None
    jurisdiction: str | None = Field(default=None, max_length=80)
    is_inclusive_default: bool = False
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool = True


class TaxRateUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=32)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=9, decimal_places=4)
    tax_category_id: UUID | None = None
    jurisdiction: str | None = Field(default=None, max_length=80)
    is_inclusive_default: bool | None = None
    description: str | None = Field(default=None, max_length=5000)
    is_active: bool | None = None


class BankAccountInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_id: UUID
    branch_id: UUID | None = None
    bank_name: str | None = Field(default=None, max_length=120)
    account_number: str | None = Field(default=None, max_length=80)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=6)
    opening_balance_date: date | None = None
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=5000)


class BankAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    account_id: UUID | None = None
    branch_id: UUID | None = None
    bank_name: str | None = Field(default=None, max_length=120)
    account_number: str | None = Field(default=None, max_length=80)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=6)
    opening_balance_date: date | None = None
    is_active: bool | None = None
    notes: str | None = Field(default=None, max_length=5000)


class BankStatementLineInput(BaseModel):
    bank_account_id: UUID
    statement_date: date
    description: str = Field(min_length=1, max_length=500)
    amount: Decimal = Field(max_digits=18, decimal_places=6)
    reference: str | None = Field(default=None, max_length=120)
    external_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_amount(self):
        if self.amount == 0:
            raise ValueError("Statement line amount cannot be zero")
        return self


class BankTransferInput(BaseModel):
    from_bank_account_id: UUID
    to_bank_account_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    transfer_date: date | None = None
    reference: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=120)

    @model_validator(mode="after")
    def validate_accounts(self):
        if self.from_bank_account_id == self.to_bank_account_id:
            raise ValueError("Transfer source and destination must differ")
        return self


class CashTransactionInput(BaseModel):
    account_id: UUID
    counter_account_id: UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    transaction_date: date | None = None
    reference: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=120)


class ReconciliationMatchInput(BaseModel):
    statement_line_id: UUID
    journal_entry_id: UUID
