"""Idempotent development seed data; creates no user or password."""

import asyncio

from sqlalchemy import select

from app.core.database import SessionFactory, engine
from app.models import Branch, Organization, Permission, Role, RolePermission, UnitOfMeasure

PERMISSIONS: dict[str, str] = {
    "dashboard.read": "View the organization dashboard.",
    "users.read": "View organization users and memberships.",
    "users.create": "Invite or add organization users.",
    "users.update": "Update organization memberships and users.",
    "users.delete": "Remove organization memberships.",
    "customers.read": "View customers.",
    "customers.create": "Create customers.",
    "customers.update": "Update customers.",
    "customers.delete": "Archive customer records.",
    "customers.export": "Export customer records.",
    "customers.import": "Import customer records.",
    "suppliers.read": "View suppliers.",
    "suppliers.create": "Create suppliers.",
    "suppliers.update": "Update suppliers.",
    "suppliers.delete": "Archive supplier records.",
    "suppliers.export": "Export supplier records.",
    "suppliers.import": "Import supplier records.",
    "products.read": "View products.",
    "products.create": "Create products.",
    "products.update": "Update products.",
    "products.delete": "Archive products.",
    "products.import": "Import products.",
    "products.export": "Export products.",
    "categories.manage": "Manage product categories.",
    "brands.manage": "Manage product brands.",
    "inventory.read": "View inventory.",
    "inventory.manage": "Manage inventory.",
    "inventory.receive": "Receive stock into inventory.",
    "inventory.issue": "Issue stock from inventory.",
    "inventory.adjust": "Create stock adjustments.",
    "inventory.approve_adjustments": "Approve and post stock adjustments.",
    "inventory.reports.read": "View inventory reports.",
    "warehouses.read": "View warehouses.",
    "warehouses.create": "Create warehouses.",
    "warehouses.update": "Update warehouses.",
    "warehouses.delete": "Archive warehouses.",
    "stock_transfers.read": "View stock transfers.",
    "stock_transfers.create": "Create stock transfers.",
    "stock_transfers.approve": "Approve stock transfers.",
    "stock_transfers.dispatch": "Dispatch stock transfers.",
    "stock_transfers.receive": "Receive stock transfers.",
    "sales.read": "View sales.",
    "sales.create": "Create sales.",
    "sales.approve": "Approve sales.",
    "sales.refund": "Refund sales.",
    "quotations.read": "View sales quotations.",
    "quotations.create": "Create sales quotations.",
    "quotations.update": "Edit draft sales quotations.",
    "quotations.approve": "Accept or reject quotations.",
    "quotations.send": "Send quotations to customers.",
    "sales_orders.read": "View sales orders.",
    "sales_orders.create": "Create sales orders.",
    "sales_orders.update": "Edit draft sales orders.",
    "sales_orders.confirm": "Confirm sales orders and reserve stock.",
    "sales_orders.cancel": "Cancel sales orders.",
    "sales_orders.fulfill": "Fulfill sales orders from inventory.",
    "invoices.read": "View customer invoices.",
    "invoices.create": "Create draft customer invoices.",
    "invoices.issue": "Issue customer invoices.",
    "invoices.cancel": "Cancel eligible customer invoices.",
    "invoices.export": "Export customer invoices.",
    "payments.read": "View customer payments.",
    "payments.create": "Record customer payments.",
    "payments.allocate": "Allocate payments to invoices.",
    "payments.reverse": "Reverse payments or record refunds.",
    "sales_returns.read": "View sales returns.",
    "sales_returns.create": "Create sales return requests.",
    "sales_returns.approve": "Approve sales return requests.",
    "sales_returns.receive": "Receive returned goods.",
    "sales_returns.refund": "Refund approved returns.",
    "credit_notes.create": "Issue invoice credit notes.",
    "sales.reports.read": "View sales and customer statement reports.",
    "purchases.read": "View purchases.",
    "purchases.create": "Create purchases.",
    "purchases.approve": "Approve purchase documents.",
    "purchases.receive": "Receive goods against purchase orders.",
    "purchases.pay": "Record supplier payments.",
    "purchases.return": "Process purchase returns.",
    "purchases.reports.read": "View purchasing reports.",
    "accounting.read": "View accounting records.",
    "accounting.post": "Post accounting entries.",
    "accounting.manage": "Manage accounting settings.",
    "accounting.reports.export": "Export accounting and financial reports.",
    "accounting.receivables.manage": "Manage customer balances, statements, and receivables reporting.",
    "accounting.payables.manage": "Manage supplier balances, statements, and payables reporting.",
    "accounting.bank.manage": "Manage bank accounts, cash transactions, and transfers.",
    "accounting.bank.reconcile": "Reconcile bank statement lines.",
    "accounting.periods.manage": "Create and close financial years and accounting periods.",
    "accounting.periods.reopen": "Reopen closed financial periods.",
    "accounting.tax.manage": "Manage tax categories and tax rates.",
    "employees.read": "View employees.",
    "employees.manage": "Manage employee records.",
    "payroll.manage": "Manage payroll.",
    "hr.departments.manage": "Manage HR departments.",
    "hr.attendance.manage": "Manage attendance records.",
    "hr.attendance.approve": "Approve attendance corrections.",
    "hr.leave.manage": "Manage leave policies and requests.",
    "hr.leave.approve": "Approve or reject leave requests.",
    "hr.salary.manage": "Manage confidential salary structures.",
    "hr.payroll.approve": "Approve payroll runs.",
    "hr.loans.manage": "Manage employee advances and loans.",
    "hr.self_service": "Access own employee self-service records.",
    "notifications.read": "View in-app notifications and alert history.",
    "notifications.manage": "Create, update and resolve notifications and alerts.",
    "reports.read": "View reports.",
    "reports.export": "Export reports.",
    "settings.manage": "Manage organization settings.",
}

ALL_PERMISSION_KEYS = set(PERMISSIONS)
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "Business Owner": ALL_PERMISSION_KEYS,
    "Admin": ALL_PERMISSION_KEYS,
    "Manager": {
        "dashboard.read", "users.read", "users.create", "users.update",
        "customers.read", "customers.create", "customers.update", "customers.import",
        "customers.export", "suppliers.read", "suppliers.create", "suppliers.update",
        "suppliers.import", "suppliers.export", "products.read", "products.create", "inventory.read",
        "inventory.manage", "sales.read", "sales.create", "sales.approve",
        "products.update", "categories.manage", "brands.manage", "warehouses.read",
        "warehouses.create", "warehouses.update", "inventory.receive", "inventory.issue",
        "inventory.adjust", "inventory.approve_adjustments", "inventory.reports.read",
        "stock_transfers.read", "stock_transfers.create", "stock_transfers.approve",
        "stock_transfers.dispatch", "stock_transfers.receive",
        "purchases.read", "purchases.create", "purchases.approve", "purchases.receive",
        "purchases.pay", "purchases.return", "purchases.reports.read",
        "accounting.read", "accounting.reports.export", "accounting.receivables.manage",
        "accounting.payables.manage", "accounting.bank.manage", "accounting.bank.reconcile",
        "accounting.periods.manage", "employees.read", "reports.read", "reports.export",
        "quotations.read", "quotations.create", "quotations.update", "quotations.send",
        "sales_orders.read", "sales_orders.create", "sales_orders.update", "sales_orders.confirm",
        "sales_orders.fulfill", "invoices.read", "invoices.create", "invoices.issue",
        "payments.read", "payments.create", "payments.allocate", "sales_returns.read",
        "sales_returns.create", "sales.reports.read",
    },
    "Accountant": {
        "dashboard.read", "accounting.read", "accounting.post", "accounting.manage",
        "accounting.reports.export", "accounting.receivables.manage", "accounting.payables.manage",
        "accounting.bank.manage", "accounting.bank.reconcile", "accounting.periods.manage",
        "accounting.periods.reopen", "accounting.tax.manage", "reports.read",
        "reports.export", "sales.read", "purchases.read", "purchases.pay", "purchases.reports.read",
        "invoices.read", "invoices.create", "invoices.issue", "payments.read",
        "payments.create", "payments.allocate", "credit_notes.create", "sales.reports.read",
        "quotations.read", "sales_orders.read",
    },
    "Sales Staff": {
        "dashboard.read", "customers.read", "customers.create", "customers.update",
        "customers.import", "customers.export", "products.read", "inventory.read", "sales.read", "sales.create", "reports.read",
        "quotations.read", "quotations.create", "quotations.update", "quotations.send",
        "sales_orders.read", "sales_orders.create", "sales_orders.update", "sales_orders.confirm",
        "sales_orders.fulfill", "invoices.read", "invoices.create", "invoices.issue",
        "payments.read", "payments.create", "payments.allocate", "sales_returns.read",
        "sales_returns.create", "sales.reports.read",
    },
    "Inventory Staff": {
        "dashboard.read", "products.read", "products.create", "products.update", "inventory.read",
        "inventory.manage", "inventory.receive", "inventory.issue", "inventory.adjust",
        "inventory.reports.read", "warehouses.read", "warehouses.create", "warehouses.update",
        "stock_transfers.read", "stock_transfers.create", "stock_transfers.dispatch", "stock_transfers.receive",
        "purchases.read", "purchases.create", "purchases.receive", "reports.read",
    },
    "HR Manager": {
        "dashboard.read", "users.read", "employees.read", "employees.manage",
        "payroll.manage", "hr.departments.manage", "hr.attendance.manage", "hr.attendance.approve",
        "hr.leave.manage", "hr.leave.approve", "hr.salary.manage", "hr.payroll.approve", "hr.loans.manage", "reports.read",
        "notifications.read", "notifications.manage",
    },
    "Viewer": {
        "dashboard.read", "customers.read", "suppliers.read", "products.read",
        "inventory.read", "sales.read", "purchases.read", "purchases.reports.read", "accounting.read",
        "employees.read", "reports.read",
        "quotations.read", "sales_orders.read", "invoices.read", "payments.read",
        "sales_returns.read", "sales.reports.read",
    },
}


async def seed_development_data(session_factory=SessionFactory) -> None:
    """Create a demo tenant, branch, permission catalog, and system roles safely."""
    async with session_factory.begin() as session:
        organization = await session.scalar(
            select(Organization).where(Organization.slug == "bizflow-demo")
        )
        if organization is None:
            organization = Organization(
                name="BizFlow Demo Organization",
                slug="bizflow-demo",
                email="demo@example.invalid",
                currency="USD",
                timezone="UTC",
            )
            session.add(organization)
            await session.flush()

        branch = await session.scalar(
            select(Branch).where(
                Branch.organization_id == organization.id,
                Branch.code == "HQ",
            )
        )
        if branch is None:
            session.add(
                Branch(
                    organization_id=organization.id,
                    name="Head Office",
                    code="HQ",
                    is_active=True,
                )
            )

        development_units = (
            ("EA", "Each", "count", 1, True),
            ("KG", "Kilogram", "mass", 1, True),
            ("G", "Gram", "mass", 0.001, False),
            ("L", "Liter", "volume", 1, True),
            ("ML", "Milliliter", "volume", 0.001, False),
            ("M", "Meter", "length", 1, True),
        )
        for code, name, dimension, factor, is_base in development_units:
            exists = await session.scalar(select(UnitOfMeasure.id).where(
                UnitOfMeasure.organization_id == organization.id,
                UnitOfMeasure.code == code,
            ))
            if exists is None:
                session.add(UnitOfMeasure(
                    organization_id=organization.id, code=code, name=name,
                    dimension=dimension, factor_to_base=factor,
                    is_base_unit=is_base, status="active",
                ))

        permission_by_key: dict[str, Permission] = {}
        for key, description in PERMISSIONS.items():
            permission = await session.scalar(
                select(Permission).where(Permission.key == key)
            )
            if permission is None:
                permission = Permission(key=key, description=description)
                session.add(permission)
                await session.flush()
            permission_by_key[key] = permission

        for role_name, permission_keys in ROLE_PERMISSIONS.items():
            role = await session.scalar(
                select(Role).where(
                    Role.organization_id == organization.id,
                    Role.name == role_name,
                )
            )
            if role is None:
                role = Role(
                    organization_id=organization.id,
                    name=role_name,
                    is_system_role=True,
                    description=f"Default {role_name.lower()} role.",
                )
                session.add(role)
                await session.flush()

            existing_ids = set(
                (
                    await session.scalars(
                        select(RolePermission.permission_id).where(
                            RolePermission.role_id == role.id
                        )
                    )
                ).all()
            )
            for key in permission_keys:
                permission = permission_by_key[key]
                if permission.id not in existing_ids:
                    session.add(
                        RolePermission(role_id=role.id, permission_id=permission.id)
                    )


async def main() -> None:
    await seed_development_data()
    await engine.dispose()
    print("Development database seed complete.")


if __name__ == "__main__":
    asyncio.run(main())
