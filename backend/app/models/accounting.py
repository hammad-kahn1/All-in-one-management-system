"""Tenant-owned double-entry accounting: chart of accounts, journals, and lines."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKeyConstraint, Index, JSON,
    Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

ACCOUNTING_JSON = JSON().with_variant(JSONB, "postgresql")
AMOUNT = Numeric(18, 6)

ACCOUNT_TYPES = ("asset", "liability", "equity", "revenue", "expense")
NORMAL_BALANCES = ("debit", "credit")
JOURNAL_STATES = ("draft", "posted", "reversed", "cancelled")


class AccountCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-scoped grouping label for chart-of-accounts entries."""

    __tablename__ = "account_categories"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_account_categories_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_account_categories_org_code"),
        UniqueConstraint("organization_id", "name", name="uq_account_categories_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        Index("ix_account_categories_org_active", "organization_id", "is_active"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class Account(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Chart-of-accounts node with optional hierarchy and opening balance."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_accounts_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_accounts_org_code"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["category_id", "organization_id"],
            ["account_categories.id", "account_categories.organization_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["parent_id", "organization_id"],
            ["accounts.id", "accounts.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "account_type IN ('asset','liability','equity','revenue','expense')",
            name="ck_accounts_type",
        ),
        CheckConstraint("normal_balance IN ('debit','credit')", name="ck_accounts_normal_balance"),
        CheckConstraint("opening_balance >= 0", name="ck_accounts_opening_balance"),
        Index("ix_accounts_org_type_active", "organization_id", "account_type", "is_active"),
        Index("ix_accounts_org_parent", "organization_id", "parent_id"),
        Index(
            "uq_accounts_org_system_role",
            "organization_id",
            "system_role",
            unique=True,
            postgresql_where=text("system_role IS NOT NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    account_type: Mapped[str] = mapped_column(String(16), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(8), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column()
    parent_id: Mapped[uuid.UUID | None] = mapped_column()
    system_role: Mapped[str | None] = mapped_column(String(40))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    opening_balance: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    opening_balance_date: Mapped[date | None] = mapped_column(Date)
    allow_posting: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    attributes: Mapped[dict] = mapped_column(ACCOUNTING_JSON, nullable=False, default=dict, server_default="{}")


class AccountingSequence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-tenant/branch journal numbering sequence."""

    __tablename__ = "accounting_sequences"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_accounting_sequences_id_organization"),
        Index(
            "uq_accounting_seq_org_branch_type",
            "organization_id", "branch_id", "document_type",
            unique=True,
            postgresql_where=text("branch_id IS NOT NULL"),
        ),
        Index(
            "uq_accounting_seq_org_global_type",
            "organization_id", "document_type",
            unique=True,
            postgresql_where=text("branch_id IS NULL"),
        ),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["branch_id", "organization_id"],
            ["branches.id", "branches.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("next_number > 0", name="ck_accounting_sequences_positive"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    next_number: Mapped[int] = mapped_column(nullable=False, default=1, server_default="1")


class JournalEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Balanced accounting entry header tied to an organization and optional branch."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_journal_entries_id_organization"),
        UniqueConstraint("organization_id", "number", name="uq_journal_entries_org_number"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["branch_id", "organization_id"],
            ["branches.id", "branches.organization_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["posted_by"], ["users.id"], ondelete="SET NULL"),
        ForeignKeyConstraint(
            ["reversal_of_id", "organization_id"],
            ["journal_entries.id", "journal_entries.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('draft','posted','reversed','cancelled')",
            name="ck_journal_entries_status",
        ),
        CheckConstraint("total_debit >= 0 AND total_credit >= 0", name="ck_journal_entries_totals"),
        Index("ix_journal_entries_org_date", "organization_id", "entry_date"),
        Index("ix_journal_entries_org_status", "organization_id", "status", "entry_date"),
        Index("ix_journal_entries_source", "organization_id", "source_type", "source_id"),
        Index(
            "uq_journal_entries_org_idempotency",
            "organization_id", "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_journal_entries_source_once",
            "organization_id", "source_type", "source_id", "journal_type",
            unique=True,
            postgresql_where=text("source_id IS NOT NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    number: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(120))
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    journal_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual", server_default="manual")
    source_type: Mapped[str | None] = mapped_column(String(40))
    source_id: Mapped[uuid.UUID | None] = mapped_column()
    reference: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    total_debit: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    total_credit: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    created_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    posted_by: Mapped[uuid.UUID | None] = mapped_column()
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversal_of_id: Mapped[uuid.UUID | None] = mapped_column()
    attributes: Mapped[dict] = mapped_column(ACCOUNTING_JSON, nullable=False, default=dict, server_default="{}")


class JournalLine(UUIDPrimaryKeyMixin, Base):
    """Debit or credit leg of a journal entry."""

    __tablename__ = "journal_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_entry_id", "organization_id"],
            ["journal_entries.id", "journal_entries.organization_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["account_id", "organization_id"],
            ["accounts.id", "accounts.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("debit >= 0 AND credit >= 0", name="ck_journal_lines_amounts"),
        CheckConstraint("NOT (debit > 0 AND credit > 0)", name="ck_journal_lines_one_side"),
        CheckConstraint("debit > 0 OR credit > 0", name="ck_journal_lines_nonzero"),
        Index("ix_journal_lines_entry", "organization_id", "journal_entry_id"),
        Index("ix_journal_lines_account", "organization_id", "account_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    line_number: Mapped[int] = mapped_column(nullable=False, default=1, server_default="1")
    description: Mapped[str | None] = mapped_column(String(500))
    debit: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    credit: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")


class FinancialYear(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization fiscal year used to group accounting periods."""

    __tablename__ = "financial_years"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_financial_years_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_financial_years_org_name"),
        UniqueConstraint("organization_id", "start_date", name="uq_financial_years_org_start"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("end_date >= start_date", name="ck_financial_years_dates"),
        CheckConstraint("status IN ('open','closed','locked')", name="ck_financial_years_status"),
        Index("ix_financial_years_org_status", "organization_id", "status", "start_date"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", server_default="open")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column(Text)


class AccountingPeriod(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Posting window inside a fiscal year; closed or locked periods reject postings."""

    __tablename__ = "accounting_periods"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_accounting_periods_id_organization"),
        UniqueConstraint("organization_id", "financial_year_id", "name", name="uq_accounting_periods_year_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["financial_year_id", "organization_id"],
            ["financial_years.id", "financial_years.organization_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("end_date >= start_date", name="ck_accounting_periods_dates"),
        CheckConstraint("status IN ('open','closed','locked')", name="ck_accounting_periods_status"),
        Index("ix_accounting_periods_org_dates", "organization_id", "start_date", "end_date"),
        Index("ix_accounting_periods_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    financial_year_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", server_default="open")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column()
    notes: Mapped[str | None] = mapped_column(Text)


class TaxCategory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Organization-defined tax grouping used by tax rates and reports."""

    __tablename__ = "tax_categories"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_tax_categories_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_tax_categories_org_code"),
        UniqueConstraint("organization_id", "name", name="uq_tax_categories_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        Index("ix_tax_categories_org_active", "organization_id", "is_active"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class TaxRate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable tax rate; rates are percentages, not hardcoded organization values."""

    __tablename__ = "tax_rates"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_tax_rates_id_organization"),
        UniqueConstraint("organization_id", "code", name="uq_tax_rates_org_code"),
        UniqueConstraint("organization_id", "name", name="uq_tax_rates_org_name"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tax_category_id", "organization_id"],
            ["tax_categories.id", "tax_categories.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("rate >= 0 AND rate <= 100", name="ck_tax_rates_percent"),
        Index("ix_tax_rates_org_active", "organization_id", "is_active"),
        Index("ix_tax_rates_org_category", "organization_id", "tax_category_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    tax_category_id: Mapped[uuid.UUID | None] = mapped_column()
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(9, 4), nullable=False)
    jurisdiction: Mapped[str | None] = mapped_column(String(80))
    is_inclusive_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class BankAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cash or bank account mapped to a posting account in the chart of accounts."""

    __tablename__ = "bank_accounts"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_bank_accounts_id_organization"),
        UniqueConstraint("organization_id", "name", name="uq_bank_accounts_org_name"),
        UniqueConstraint("organization_id", "account_id", name="uq_bank_accounts_org_account"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["account_id", "organization_id"],
            ["accounts.id", "accounts.organization_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["branch_id", "organization_id"],
            ["branches.id", "branches.organization_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("opening_balance >= 0", name="ck_bank_accounts_opening_balance"),
        Index("ix_bank_accounts_org_active", "organization_id", "is_active"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    branch_id: Mapped[uuid.UUID | None] = mapped_column()
    account_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    bank_name: Mapped[str | None] = mapped_column(String(120))
    account_number: Mapped[str | None] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    opening_balance: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False, default=0, server_default="0")
    opening_balance_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text)


class BankStatementLine(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Statement line used for bank reconciliation against posted journal entries."""

    __tablename__ = "bank_statement_lines"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", name="uq_bank_statement_lines_id_organization"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["bank_account_id", "organization_id"],
            ["bank_accounts.id", "bank_accounts.organization_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["matched_journal_entry_id", "organization_id"],
            ["journal_entries.id", "journal_entries.organization_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(["reconciled_by"], ["users.id"], ondelete="SET NULL"),
        ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        CheckConstraint("amount <> 0", name="ck_bank_statement_lines_amount"),
        CheckConstraint("status IN ('unreconciled','reconciled','void')", name="ck_bank_statement_lines_status"),
        Index("ix_bank_statement_lines_account_date", "organization_id", "bank_account_id", "statement_date"),
        Index("ix_bank_statement_lines_status", "organization_id", "status"),
        Index(
            "uq_bank_statement_lines_external",
            "organization_id", "bank_account_id", "external_id",
            unique=True,
            postgresql_where=text("external_id IS NOT NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    bank_account_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(120))
    statement_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(AMOUNT, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unreconciled", server_default="unreconciled")
    matched_journal_entry_id: Mapped[uuid.UUID | None] = mapped_column()
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reconciled_by: Mapped[uuid.UUID | None] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = mapped_column()
