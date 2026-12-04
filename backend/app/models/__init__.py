"""Import all mapped entities so SQLAlchemy and Alembic see complete metadata."""

from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.customer import Customer, CustomerAddress, CustomerContact, CustomerNote
from app.models.customer_category import CustomerCategory
from app.models.email_verification_token import EmailVerificationToken
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.password_reset_token import PasswordResetToken
from app.models.permission import Permission
from app.models.refresh_token import RefreshToken
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user import User
from app.models.user_role import UserRole
from app.models.user_session import UserSession
from app.models.inventory import (
    Product, ProductBrand, ProductCategory, ProductImage, ProductVariant, ReorderRule,
    StockAdjustment, StockAdjustmentItem, StockBalance, StockMovement, StockReservation,
    StockTransfer, StockTransferItem, UnitOfMeasure, Warehouse, WarehouseLocation,
)
from app.models.supplier import Supplier, SupplierAddress, SupplierContact, SupplierNote
from app.models.supplier_category import SupplierCategory
from app.models.sales import (
    CreditNote, CreditNoteItem, Invoice, InvoiceItem, Payment, PaymentAllocation,
    Quotation, QuotationItem, Refund, SalesOrder, SalesOrderItem, SalesReturn,
    SalesReturnItem, SalesSequence,
)
from app.models.purchasing import (
    GoodsReceipt, GoodsReceiptItem, PurchaseOrder, PurchaseOrderItem, PurchaseRequisition,
    PurchaseRequisitionItem, PurchaseReturn, PurchaseReturnItem, PurchaseSequence,
    SupplierBill, SupplierBillItem, SupplierPayment, SupplierPaymentAllocation,
)
from app.models.accounting import (
    Account, AccountCategory, AccountingPeriod, AccountingSequence, BankAccount,
    BankStatementLine, FinancialYear, JournalEntry, JournalLine, TaxCategory, TaxRate,
)
from app.models.hr import Attendance, Department, Employee, EmployeeHistory, EmployeeLoan, LeaveRequest, LeaveType, PayrollLine, PayrollRun, SalaryStructure

__all__ = [
    "AuditLog",
    "Branch",
    "Customer",
    "CustomerAddress",
    "CustomerContact",
    "CustomerNote",
    "CustomerCategory",
    "EmailVerificationToken",
    "Membership",
    "Organization",
    "PasswordResetToken",
    "Permission",
    "RefreshToken",
    "Role",
    "RolePermission",
    "User",
    "UserRole",
    "UserSession",
    "Supplier",
    "SupplierAddress",
    "SupplierContact",
    "SupplierNote",
    "SupplierCategory",
    "Product",
    "ProductBrand",
    "ProductCategory",
    "ProductImage",
    "ProductVariant",
    "ReorderRule",
    "StockAdjustment",
    "StockAdjustmentItem",
    "StockBalance",
    "StockMovement",
    "StockReservation",
    "StockTransfer",
    "StockTransferItem",
    "UnitOfMeasure",
    "Warehouse",
    "WarehouseLocation",
    "CreditNote", "CreditNoteItem", "Invoice", "InvoiceItem", "Payment",
    "PaymentAllocation", "Quotation", "QuotationItem", "Refund", "SalesOrder",
    "SalesOrderItem", "SalesReturn", "SalesReturnItem", "SalesSequence",
    "GoodsReceipt", "GoodsReceiptItem", "PurchaseOrder", "PurchaseOrderItem", "PurchaseRequisition",
    "PurchaseRequisitionItem", "PurchaseReturn", "PurchaseReturnItem", "PurchaseSequence",
    "SupplierBill", "SupplierBillItem", "SupplierPayment", "SupplierPaymentAllocation",
    "Account", "AccountCategory", "AccountingPeriod", "AccountingSequence", "BankAccount",
    "BankStatementLine", "FinancialYear", "JournalEntry", "JournalLine", "TaxCategory", "TaxRate",
    "Attendance", "Department", "Employee", "EmployeeHistory", "EmployeeLoan", "LeaveRequest", "LeaveType", "PayrollLine", "PayrollRun", "SalaryStructure",
]
