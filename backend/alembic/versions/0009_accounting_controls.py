"""Add tax configuration, financial periods, bank accounts, and reconciliation."""

from typing import Sequence, Union

from alembic import op

revision: str = "0009_accounting_controls"
down_revision: Union[str, None] = "0008_accounting"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STATEMENTS = (
    """
CREATE TABLE financial_years (
  organization_id UUID NOT NULL, name VARCHAR(80) NOT NULL, start_date DATE NOT NULL,
  end_date DATE NOT NULL, status VARCHAR(16) DEFAULT 'open' NOT NULL,
  closed_at TIMESTAMP WITH TIME ZONE, closed_by UUID, notes TEXT,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_financial_years PRIMARY KEY (id),
  CONSTRAINT uq_financial_years_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_financial_years_org_name UNIQUE (organization_id, name),
  CONSTRAINT uq_financial_years_org_start UNIQUE (organization_id, start_date),
  CONSTRAINT fk_financial_years_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_financial_years_closed_by_users FOREIGN KEY(closed_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_financial_years_dates CHECK (end_date >= start_date),
  CONSTRAINT ck_financial_years_status CHECK (status IN ('open','closed','locked'))
)
""",
    "CREATE INDEX ix_financial_years_org_status ON financial_years (organization_id, status, start_date)",
    """
CREATE TABLE accounting_periods (
  organization_id UUID NOT NULL, financial_year_id UUID NOT NULL, name VARCHAR(80) NOT NULL,
  start_date DATE NOT NULL, end_date DATE NOT NULL, status VARCHAR(16) DEFAULT 'open' NOT NULL,
  closed_at TIMESTAMP WITH TIME ZONE, closed_by UUID, notes TEXT,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_accounting_periods PRIMARY KEY (id),
  CONSTRAINT uq_accounting_periods_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_accounting_periods_year_name UNIQUE (organization_id, financial_year_id, name),
  CONSTRAINT fk_accounting_periods_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_accounting_periods_financial_year_id_financial_years FOREIGN KEY(financial_year_id, organization_id) REFERENCES financial_years (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_accounting_periods_closed_by_users FOREIGN KEY(closed_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_accounting_periods_dates CHECK (end_date >= start_date),
  CONSTRAINT ck_accounting_periods_status CHECK (status IN ('open','closed','locked'))
)
""",
    "CREATE INDEX ix_accounting_periods_org_dates ON accounting_periods (organization_id, start_date, end_date)",
    "CREATE INDEX ix_accounting_periods_org_status ON accounting_periods (organization_id, status)",
    """
CREATE TABLE tax_categories (
  organization_id UUID NOT NULL, code VARCHAR(32) NOT NULL, name VARCHAR(120) NOT NULL,
  description TEXT, is_active BOOLEAN DEFAULT 'true' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_tax_categories PRIMARY KEY (id),
  CONSTRAINT uq_tax_categories_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_tax_categories_org_code UNIQUE (organization_id, code),
  CONSTRAINT uq_tax_categories_org_name UNIQUE (organization_id, name),
  CONSTRAINT fk_tax_categories_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
)
""",
    "CREATE INDEX ix_tax_categories_org_active ON tax_categories (organization_id, is_active)",
    """
CREATE TABLE tax_rates (
  organization_id UUID NOT NULL, tax_category_id UUID, code VARCHAR(32) NOT NULL,
  name VARCHAR(120) NOT NULL, rate NUMERIC(9,4) NOT NULL, jurisdiction VARCHAR(80),
  is_inclusive_default BOOLEAN DEFAULT 'false' NOT NULL, description TEXT,
  is_active BOOLEAN DEFAULT 'true' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_tax_rates PRIMARY KEY (id),
  CONSTRAINT uq_tax_rates_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_tax_rates_org_code UNIQUE (organization_id, code),
  CONSTRAINT uq_tax_rates_org_name UNIQUE (organization_id, name),
  CONSTRAINT fk_tax_rates_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_tax_rates_tax_category_id_tax_categories FOREIGN KEY(tax_category_id, organization_id) REFERENCES tax_categories (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_tax_rates_percent CHECK (rate >= 0 AND rate <= 100)
)
""",
    "CREATE INDEX ix_tax_rates_org_active ON tax_rates (organization_id, is_active)",
    "CREATE INDEX ix_tax_rates_org_category ON tax_rates (organization_id, tax_category_id)",
    """
CREATE TABLE bank_accounts (
  organization_id UUID NOT NULL, branch_id UUID, account_id UUID NOT NULL,
  name VARCHAR(120) NOT NULL, bank_name VARCHAR(120), account_number VARCHAR(80),
  currency VARCHAR(3) DEFAULT 'USD' NOT NULL, opening_balance NUMERIC(18,6) DEFAULT '0' NOT NULL,
  opening_balance_date DATE, is_active BOOLEAN DEFAULT 'true' NOT NULL, notes TEXT,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_bank_accounts PRIMARY KEY (id),
  CONSTRAINT uq_bank_accounts_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_bank_accounts_org_name UNIQUE (organization_id, name),
  CONSTRAINT uq_bank_accounts_org_account UNIQUE (organization_id, account_id),
  CONSTRAINT fk_bank_accounts_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_bank_accounts_account_id_accounts FOREIGN KEY(account_id, organization_id) REFERENCES accounts (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_bank_accounts_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_bank_accounts_opening_balance CHECK (opening_balance >= 0)
)
""",
    "CREATE INDEX ix_bank_accounts_org_active ON bank_accounts (organization_id, is_active)",
    """
CREATE TABLE bank_statement_lines (
  organization_id UUID NOT NULL, bank_account_id UUID NOT NULL, external_id VARCHAR(120),
  statement_date DATE NOT NULL, description VARCHAR(500) NOT NULL, reference VARCHAR(120),
  amount NUMERIC(18,6) NOT NULL, status VARCHAR(16) DEFAULT 'unreconciled' NOT NULL,
  matched_journal_entry_id UUID, reconciled_at TIMESTAMP WITH TIME ZONE, reconciled_by UUID,
  created_by UUID, id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_bank_statement_lines PRIMARY KEY (id),
  CONSTRAINT uq_bank_statement_lines_id_organization UNIQUE (id, organization_id),
  CONSTRAINT fk_bank_statement_lines_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_bank_statement_lines_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id, organization_id) REFERENCES bank_accounts (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_bank_statement_lines_matched_journal_entry_id_journal_entries FOREIGN KEY(matched_journal_entry_id, organization_id) REFERENCES journal_entries (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_bank_statement_lines_reconciled_by_users FOREIGN KEY(reconciled_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_bank_statement_lines_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_bank_statement_lines_amount CHECK (amount <> 0),
  CONSTRAINT ck_bank_statement_lines_status CHECK (status IN ('unreconciled','reconciled','void'))
)
""",
    "CREATE INDEX ix_bank_statement_lines_account_date ON bank_statement_lines (organization_id, bank_account_id, statement_date)",
    "CREATE INDEX ix_bank_statement_lines_status ON bank_statement_lines (organization_id, status)",
    "CREATE UNIQUE INDEX uq_bank_statement_lines_external ON bank_statement_lines (organization_id, bank_account_id, external_id) WHERE external_id IS NOT NULL",
)

_TABLES = (
    "bank_statement_lines", "bank_accounts", "tax_rates", "tax_categories",
    "accounting_periods", "financial_years",
)


def upgrade() -> None:
    for statement in _STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f'DROP TABLE "{table}"')
