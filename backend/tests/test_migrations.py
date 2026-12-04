"""Migration lifecycle checks in an isolated PostgreSQL schema."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.asyncio


async def test_migration_chain_upgrades_and_downgrades(isolated_postgres_engine):
    engine, _schema = isolated_postgres_engine
    config = Config(str(BACKEND_ROOT / "alembic.ini"))

    async with engine.connect() as connection:
        def upgrade(sync_connection):
            config.attributes["connection"] = sync_connection
            command.upgrade(config, "head")

        await connection.run_sync(upgrade)
        tables = set(
            (
                await connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = current_schema()"
                    )
                )
            ).scalars()
        )
        assert {
            "organizations", "branches", "users", "memberships", "roles",
            "permissions", "role_permissions", "user_roles", "audit_logs",
            "user_sessions", "refresh_tokens", "password_reset_tokens",
            "email_verification_tokens",
            "customer_categories", "supplier_categories", "customers", "suppliers",
            "customer_addresses", "customer_contacts", "customer_notes",
            "supplier_addresses", "supplier_contacts", "supplier_notes",
            "sales_sequences", "quotations", "quotation_items", "sales_orders",
            "sales_order_items", "invoices", "invoice_items", "payments",
            "payment_allocations", "credit_notes", "credit_note_items",
            "sales_returns", "sales_return_items", "refunds",
            "account_categories", "accounts", "accounting_sequences",
            "journal_entries", "journal_lines",
            "financial_years", "accounting_periods", "tax_categories", "tax_rates",
            "bank_accounts", "bank_statement_lines",
            "hr_departments", "hr_employees", "hr_employee_history", "hr_attendance",
            "hr_leave_types", "hr_leave_requests", "hr_salary_structures", "hr_payroll_runs",
            "hr_payroll_lines", "hr_employee_loans",
            "alembic_version",
        }.issubset(tables)
        token_columns = set(
            (
                await connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() "
                        "AND table_name = 'email_verification_tokens'"
                    )
                )
            ).scalars()
        )
        assert "membership_id" in token_columns

        def downgrade(sync_connection):
            config.attributes["connection"] = sync_connection
            command.downgrade(config, "base")

        await connection.run_sync(downgrade)
        remaining = set(
            (
                await connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = current_schema()"
                    )
                )
            ).scalars()
        )
        assert not remaining.intersection(
            {
                "organizations", "branches", "users", "memberships", "roles",
                "permissions", "user_sessions", "refresh_tokens",
                "password_reset_tokens", "email_verification_tokens",
                "customer_categories", "supplier_categories", "customers", "suppliers",
                "customer_addresses", "customer_contacts", "customer_notes",
                "supplier_addresses", "supplier_contacts", "supplier_notes",
                "account_categories", "accounts", "accounting_sequences",
                "journal_entries", "journal_lines",
                "financial_years", "accounting_periods", "tax_categories", "tax_rates",
                "bank_accounts", "bank_statement_lines",
                "hr_departments", "hr_employees", "hr_employee_history", "hr_attendance",
                "hr_leave_types", "hr_leave_requests", "hr_salary_structures", "hr_payroll_runs",
                "hr_payroll_lines", "hr_employee_loans",
            }
        )
