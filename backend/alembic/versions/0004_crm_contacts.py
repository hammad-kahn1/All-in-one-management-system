"""Add tenant-scoped customer and supplier CRM records.

Revision ID: 0004_crm_contacts
Revises: 0003_invitation_membership_link
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_crm_contacts"
down_revision: Union[str, None] = "0003_invitation_membership_link"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _category_table(name: str, prefix: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.UniqueConstraint("id", "organization_id", name=f"uq_{prefix}_categories_id_organization"),
        sa.UniqueConstraint("organization_id", "name", name=f"uq_{prefix}_categories_organization_name"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE", name=f"fk_{name}_organization_id_organizations"),
    )
    op.create_index(f"ix_{name}_organization", name, ["organization_id"])


def _entity_table(name: str, prefix: str) -> None:
    category = f"{prefix}_categories"
    columns = [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
    ]
    if prefix == "customer":
        columns.extend([
            sa.Column("customer_type", sa.String(16), nullable=False),
            sa.Column("full_name", sa.String(200)),
            sa.Column("company_name", sa.String(200)),
        ])
    else:
        columns.append(sa.Column("company_name", sa.String(200), nullable=False))
        columns.append(sa.Column("contact_person", sa.String(200)))
    columns.extend([
        sa.Column("email", sa.String(320)),
        sa.Column("phone", sa.String(40)),
        sa.Column("alternative_phone", sa.String(40)),
        sa.Column("tax_identification_number", sa.String(100)),
        sa.Column("website", sa.String(2048)),
        sa.Column("category_id", sa.Uuid()),
    ])
    if prefix == "customer":
        columns.append(sa.Column("credit_limit", sa.Numeric(14, 2), server_default="0", nullable=False))
    columns.extend([
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
        sa.Column("payment_terms", sa.String(120)),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{name}"),
        sa.UniqueConstraint("id", "organization_id", name=f"uq_{name}_id_organization"),
        sa.UniqueConstraint("organization_id", "code", name=f"uq_{name}_organization_code"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE", name=f"fk_{name}_organization_id_organizations"),
        sa.ForeignKeyConstraint(["category_id", "organization_id"], [f"{category}.id", f"{category}.organization_id"], ondelete="RESTRICT", name=f"fk_{name}_category_id_{category}"),
    ])
    if prefix == "customer":
        columns.extend([
            sa.CheckConstraint("customer_type IN ('individual', 'company')", name="ck_customers_customer_type_valid"),
            sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_customers_customer_status_valid"),
            sa.CheckConstraint("credit_limit >= 0", name="ck_customers_customer_credit_limit_nonnegative"),
            sa.CheckConstraint("(customer_type = 'individual' AND full_name IS NOT NULL AND company_name IS NULL) OR (customer_type = 'company' AND company_name IS NOT NULL)", name="ck_customers_customer_name_matches_type"),
        ])
    else:
        columns.append(sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_suppliers_supplier_status_valid"))
    op.create_table(name, *columns)
    if prefix == "customer":
        op.create_index("ix_customers_org_name", name, ["organization_id", "full_name", "company_name"])
    else:
        op.create_index("ix_suppliers_org_name", name, ["organization_id", "company_name"])
    op.create_index(f"ix_{name}_org_email", name, ["organization_id", "email"])
    op.create_index(f"ix_{name}_org_status", name, ["organization_id", "status", "archived_at"])


def _child_tables(prefix: str) -> None:
    plural = "customers" if prefix == "customer" else "suppliers"
    entity_plural = "customer" if prefix == "customer" else "supplier"
    for suffix, fields in {
        "addresses": [
            sa.Column("address_type", sa.String(16), nullable=False),
            sa.Column("street", sa.String(300), nullable=False),
            sa.Column("city", sa.String(120), nullable=False),
            sa.Column("state", sa.String(120)),
            sa.Column("postal_code", sa.String(32)),
            sa.Column("country", sa.String(2), nullable=False),
            sa.Column("is_default_billing", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("is_default_shipping", sa.Boolean(), server_default=sa.false(), nullable=False),
        ],
        "contacts": [
            sa.Column("full_name", sa.String(200), nullable=False),
            sa.Column("job_title", sa.String(120)),
            sa.Column("email", sa.String(320)),
            sa.Column("phone", sa.String(40)),
            sa.Column("department", sa.String(120)),
            sa.Column("is_primary", sa.Boolean(), server_default=sa.false(), nullable=False),
        ],
        "notes": [
            sa.Column("user_id", sa.Uuid()),
            sa.Column("body", sa.Text(), nullable=False),
        ],
    }.items():
        table = f"{prefix}_{suffix}"
        note = suffix == "notes"
        cols = [
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("organization_id", sa.Uuid(), nullable=False),
            sa.Column(f"{entity_plural[:-1]}_id", sa.Uuid(), nullable=False),
        ]
        cols.extend(fields)
        cols.append(sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
        if not note:
            cols.append(sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
        cols.extend([
            sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
            sa.ForeignKeyConstraint([f"{entity_plural[:-1]}_id", "organization_id"], [f"{plural}.id", f"{plural}.organization_id"], ondelete="CASCADE", name=f"fk_{table}_{entity_plural[:-1]}_id_{plural}"),
        ])
        if note:
            cols.append(sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL", name=f"fk_{table}_user_id_users"))
        elif suffix == "addresses":
            cols.append(sa.CheckConstraint("address_type IN ('billing', 'shipping', 'other')", name=f"ck_{table}_{prefix}_address_type_valid"))
        op.create_table(table, *cols)
        if note:
            op.create_index(f"ix_{table}_{entity_plural}_created", table, ["organization_id", f"{entity_plural[:-1]}_id", "created_at"])
        else:
            op.create_index(f"ix_{table}_{entity_plural}", table, ["organization_id", f"{entity_plural[:-1]}_id"])
            if suffix == "addresses":
                parent_col = f"{entity_plural[:-1]}_id"
                op.create_index(f"uq_{table}_default_billing", table, ["organization_id", parent_col], unique=True, postgresql_where=sa.text("is_default_billing IS TRUE"))
                op.create_index(f"uq_{table}_default_shipping", table, ["organization_id", parent_col], unique=True, postgresql_where=sa.text("is_default_shipping IS TRUE"))
            elif suffix == "contacts":
                op.create_index(f"uq_{table}_primary", table, ["organization_id", f"{entity_plural[:-1]}_id"], unique=True, postgresql_where=sa.text("is_primary IS TRUE"))


def upgrade() -> None:
    _category_table("customer_categories", "customer")
    _category_table("supplier_categories", "supplier")
    _entity_table("customers", "customer")
    _entity_table("suppliers", "supplier")
    _child_tables("customer")
    _child_tables("supplier")


def downgrade() -> None:
    for table in ("supplier_notes", "supplier_contacts", "supplier_addresses", "customer_notes", "customer_contacts", "customer_addresses", "suppliers", "customers", "supplier_categories", "customer_categories"):
        op.drop_table(table)
