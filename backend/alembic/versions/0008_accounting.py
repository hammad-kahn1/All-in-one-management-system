"""Create chart of accounts, journal entries, and accounting sequences."""

from typing import Sequence, Union

from alembic import op

revision: str = "0008_accounting"
down_revision: Union[str, None] = "0007_purchasing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_S = (
    """
CREATE TABLE account_categories (
  organization_id UUID NOT NULL, code VARCHAR(32) NOT NULL, name VARCHAR(120) NOT NULL, description TEXT,
  is_active BOOLEAN DEFAULT 'true' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_account_categories PRIMARY KEY (id),
  CONSTRAINT uq_account_categories_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_account_categories_org_code UNIQUE (organization_id, code),
  CONSTRAINT uq_account_categories_org_name UNIQUE (organization_id, name),
  CONSTRAINT fk_account_categories_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
)
""",
    "CREATE INDEX ix_account_categories_org_active ON account_categories (organization_id, is_active)",
    """
CREATE TABLE accounts (
  organization_id UUID NOT NULL, code VARCHAR(32) NOT NULL, name VARCHAR(160) NOT NULL, description TEXT,
  account_type VARCHAR(16) NOT NULL, normal_balance VARCHAR(8) NOT NULL, category_id UUID, parent_id UUID,
  system_role VARCHAR(40), currency VARCHAR(3) DEFAULT 'USD' NOT NULL,
  opening_balance NUMERIC(18,6) DEFAULT '0' NOT NULL, opening_balance_date DATE,
  allow_posting BOOLEAN DEFAULT 'true' NOT NULL, is_active BOOLEAN DEFAULT 'true' NOT NULL,
  is_system BOOLEAN DEFAULT 'false' NOT NULL, attributes JSONB DEFAULT '{}' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_accounts PRIMARY KEY (id),
  CONSTRAINT uq_accounts_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_accounts_org_code UNIQUE (organization_id, code),
  CONSTRAINT fk_accounts_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_accounts_category_id_account_categories FOREIGN KEY(category_id, organization_id) REFERENCES account_categories (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_accounts_parent_id_accounts FOREIGN KEY(parent_id, organization_id) REFERENCES accounts (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_accounts_type CHECK (account_type IN ('asset','liability','equity','revenue','expense')),
  CONSTRAINT ck_accounts_normal_balance CHECK (normal_balance IN ('debit','credit')),
  CONSTRAINT ck_accounts_opening_balance CHECK (opening_balance >= 0)
)
""",
    "CREATE INDEX ix_accounts_org_type_active ON accounts (organization_id, account_type, is_active)",
    "CREATE INDEX ix_accounts_org_parent ON accounts (organization_id, parent_id)",
    "CREATE UNIQUE INDEX uq_accounts_org_system_role ON accounts (organization_id, system_role) WHERE system_role IS NOT NULL",
    """
CREATE TABLE accounting_sequences (
  organization_id UUID NOT NULL, branch_id UUID, document_type VARCHAR(32) NOT NULL, prefix VARCHAR(16) NOT NULL,
  next_number INTEGER DEFAULT '1' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_accounting_sequences PRIMARY KEY (id),
  CONSTRAINT uq_accounting_sequences_id_organization UNIQUE (id, organization_id),
  CONSTRAINT fk_accounting_sequences_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_accounting_sequences_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_accounting_sequences_positive CHECK (next_number > 0)
)
""",
    "CREATE UNIQUE INDEX uq_accounting_seq_org_branch_type ON accounting_sequences (organization_id, branch_id, document_type) WHERE branch_id IS NOT NULL",
    "CREATE UNIQUE INDEX uq_accounting_seq_org_global_type ON accounting_sequences (organization_id, document_type) WHERE branch_id IS NULL",
    """
CREATE TABLE journal_entries (
  organization_id UUID NOT NULL, branch_id UUID, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(120),
  entry_date DATE NOT NULL, journal_type VARCHAR(32) DEFAULT 'manual' NOT NULL,
  source_type VARCHAR(40), source_id UUID, reference VARCHAR(120), description TEXT,
  status VARCHAR(16) DEFAULT 'draft' NOT NULL, currency VARCHAR(3) DEFAULT 'USD' NOT NULL,
  total_debit NUMERIC(18,6) DEFAULT '0' NOT NULL, total_credit NUMERIC(18,6) DEFAULT '0' NOT NULL,
  created_by UUID NOT NULL, posted_by UUID, posted_at TIMESTAMP WITH TIME ZONE,
  reversed_at TIMESTAMP WITH TIME ZONE, reversal_of_id UUID, attributes JSONB DEFAULT '{}' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_journal_entries PRIMARY KEY (id),
  CONSTRAINT uq_journal_entries_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_journal_entries_org_number UNIQUE (organization_id, number),
  CONSTRAINT fk_journal_entries_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_journal_entries_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_journal_entries_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_journal_entries_posted_by_users FOREIGN KEY(posted_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_journal_entries_reversal_of_id_journal_entries FOREIGN KEY(reversal_of_id, organization_id) REFERENCES journal_entries (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_journal_entries_status CHECK (status IN ('draft','posted','reversed','cancelled')),
  CONSTRAINT ck_journal_entries_totals CHECK (total_debit >= 0 AND total_credit >= 0)
)
""",
    "CREATE INDEX ix_journal_entries_org_date ON journal_entries (organization_id, entry_date)",
    "CREATE INDEX ix_journal_entries_org_status ON journal_entries (organization_id, status, entry_date)",
    "CREATE INDEX ix_journal_entries_source ON journal_entries (organization_id, source_type, source_id)",
    "CREATE UNIQUE INDEX uq_journal_entries_org_idempotency ON journal_entries (organization_id, idempotency_key) WHERE idempotency_key IS NOT NULL",
    "CREATE UNIQUE INDEX uq_journal_entries_source_once ON journal_entries (organization_id, source_type, source_id, journal_type) WHERE source_id IS NOT NULL",
    """
CREATE TABLE journal_lines (
  organization_id UUID NOT NULL, journal_entry_id UUID NOT NULL, account_id UUID NOT NULL,
  line_number INTEGER DEFAULT '1' NOT NULL, description VARCHAR(500),
  debit NUMERIC(18,6) DEFAULT '0' NOT NULL, credit NUMERIC(18,6) DEFAULT '0' NOT NULL,
  id UUID NOT NULL,
  CONSTRAINT pk_journal_lines PRIMARY KEY (id),
  CONSTRAINT fk_journal_lines_journal_entry_id_journal_entries FOREIGN KEY(journal_entry_id, organization_id) REFERENCES journal_entries (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_journal_lines_account_id_accounts FOREIGN KEY(account_id, organization_id) REFERENCES accounts (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_journal_lines_amounts CHECK (debit >= 0 AND credit >= 0),
  CONSTRAINT ck_journal_lines_one_side CHECK (NOT (debit > 0 AND credit > 0)),
  CONSTRAINT ck_journal_lines_nonzero CHECK (debit > 0 OR credit > 0)
)
""",
    "CREATE INDEX ix_journal_lines_entry ON journal_lines (organization_id, journal_entry_id)",
    "CREATE INDEX ix_journal_lines_account ON journal_lines (organization_id, account_id)",
)

_TABLES = (
    "journal_lines", "journal_entries", "accounting_sequences", "accounts", "account_categories",
)


def upgrade() -> None:
    for statement in _S:
        op.execute(statement)


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f'DROP TABLE "{table}"')
