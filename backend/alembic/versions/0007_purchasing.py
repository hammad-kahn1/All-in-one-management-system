"""Create purchasing and procurement tables."""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_purchasing"
down_revision: Union[str, None] = "0006_sales"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_S = (
    """
CREATE TABLE purchase_sequences (
  organization_id UUID NOT NULL, branch_id UUID, document_type VARCHAR(32) NOT NULL, prefix VARCHAR(16) NOT NULL, next_number INTEGER DEFAULT '1' NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_purchase_sequences PRIMARY KEY (id), CONSTRAINT uq_purchase_sequences_id_organization UNIQUE (id, organization_id),
  CONSTRAINT fk_purchase_sequences_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE,
  CONSTRAINT fk_purchase_sequences_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_sequences_positive CHECK (next_number > 0)
)
""",
    "CREATE UNIQUE INDEX uq_purchase_seq_org_branch_type ON purchase_sequences (organization_id, branch_id, document_type) WHERE branch_id IS NOT NULL",
    "CREATE UNIQUE INDEX uq_purchase_seq_org_global_type ON purchase_sequences (organization_id, document_type) WHERE branch_id IS NULL",
    """
CREATE TABLE purchase_requisitions (
  organization_id UUID NOT NULL, branch_id UUID, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL, status VARCHAR(20) DEFAULT 'draft' NOT NULL,
  requested_by UUID NOT NULL, approved_by UUID, preferred_supplier_id UUID, required_date DATE, notes TEXT,
  attachments JSONB DEFAULT '[]' NOT NULL, submitted_at TIMESTAMP WITH TIME ZONE, approved_at TIMESTAMP WITH TIME ZONE, rejected_at TIMESTAMP WITH TIME ZONE, cancelled_at TIMESTAMP WITH TIME ZONE, rejection_reason TEXT,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_purchase_requisitions PRIMARY KEY (id), CONSTRAINT uq_purchase_requisitions_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_purchase_requisitions_org_number UNIQUE (organization_id, number), CONSTRAINT uq_purchase_requisitions_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_purchase_requisitions_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_requisitions_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_requisitions_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_requisitions_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT fk_purchase_requisitions_preferred_supplier_id_suppliers FOREIGN KEY(preferred_supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_requisitions_status CHECK (status IN ('draft','submitted','approved','rejected','cancelled'))
)
""",
    "CREATE INDEX ix_purchase_requisitions_org_status ON purchase_requisitions (organization_id, status, created_at)",
    """
CREATE TABLE purchase_orders (
  organization_id UUID NOT NULL, branch_id UUID, supplier_id UUID NOT NULL, warehouse_id UUID NOT NULL, requisition_id UUID, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL,
  status VARCHAR(24) DEFAULT 'draft' NOT NULL, order_date DATE NOT NULL, expected_date DATE, currency VARCHAR(3) NOT NULL,
  subtotal NUMERIC(18, 6) NOT NULL, discount_total NUMERIC(18, 6) NOT NULL, tax_total NUMERIC(18, 6) NOT NULL, additional_charges NUMERIC(18, 6) DEFAULT '0' NOT NULL, grand_total NUMERIC(18, 6) NOT NULL,
  notes TEXT, terms TEXT, supplier_name_snapshot VARCHAR(240) NOT NULL, created_by UUID NOT NULL, approved_by UUID, approved_at TIMESTAMP WITH TIME ZONE, sent_at TIMESTAMP WITH TIME ZONE, cancelled_at TIMESTAMP WITH TIME ZONE,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_purchase_orders PRIMARY KEY (id), CONSTRAINT uq_purchase_orders_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_purchase_orders_org_number UNIQUE (organization_id, number), CONSTRAINT uq_purchase_orders_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_purchase_orders_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_supplier_id_suppliers FOREIGN KEY(supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_warehouse_id_warehouses FOREIGN KEY(warehouse_id, organization_id) REFERENCES warehouses (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_requisition_id_purchase_requisitions FOREIGN KEY(requisition_id, organization_id) REFERENCES purchase_requisitions (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_orders_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE SET NULL,
  CONSTRAINT ck_purchase_orders_status CHECK (status IN ('draft','pending_approval','approved','sent','partially_received','received','cancelled')),
  CONSTRAINT ck_purchase_orders_totals CHECK (subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND additional_charges >= 0 AND grand_total >= 0)
)
""",
    "CREATE INDEX ix_purchase_orders_org_status ON purchase_orders (organization_id, status, order_date)",
    "CREATE INDEX ix_purchase_orders_supplier ON purchase_orders (organization_id, supplier_id, created_at)",
    """
CREATE TABLE purchase_requisition_items (
  organization_id UUID NOT NULL, requisition_id UUID NOT NULL, product_id UUID NOT NULL, variant_id UUID, preferred_supplier_id UUID, quantity NUMERIC(18, 4) NOT NULL, notes VARCHAR(1000), id UUID NOT NULL,
  CONSTRAINT pk_purchase_requisition_items PRIMARY KEY (id),
  CONSTRAINT fk_purchase_requisition_items_requisition_id_purchase_requi_d12f FOREIGN KEY(requisition_id, organization_id) REFERENCES purchase_requisitions (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_purchase_requisition_items_product_id_products FOREIGN KEY(product_id, organization_id) REFERENCES products (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_requisition_items_variant_id_product_variants FOREIGN KEY(variant_id, organization_id, product_id) REFERENCES product_variants (id, organization_id, product_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_requisition_items_preferred_supplier_id_suppliers FOREIGN KEY(preferred_supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_requisition_items_qty CHECK (quantity > 0)
)
""",
    "CREATE INDEX ix_purchase_requisition_items_parent ON purchase_requisition_items (organization_id, requisition_id)",
    """
CREATE TABLE purchase_order_items (
  organization_id UUID NOT NULL, purchase_order_id UUID NOT NULL, product_id UUID NOT NULL, variant_id UUID, unit_id UUID NOT NULL,
  sku_snapshot VARCHAR(64) NOT NULL, product_name_snapshot VARCHAR(240) NOT NULL, unit_code_snapshot VARCHAR(24) NOT NULL,
  quantity NUMERIC(18, 4) NOT NULL, received_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL, rejected_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL,
  unit_price NUMERIC(18, 6) NOT NULL, discount_type VARCHAR(16) DEFAULT 'none' NOT NULL, discount_value NUMERIC(18, 6) DEFAULT '0' NOT NULL, discount_amount NUMERIC(18, 6) NOT NULL,
  tax_rate NUMERIC(7, 4) DEFAULT '0' NOT NULL, tax_inclusive BOOLEAN DEFAULT 'false' NOT NULL, tax_amount NUMERIC(18, 6) NOT NULL, line_subtotal NUMERIC(18, 6) NOT NULL, line_total NUMERIC(18, 6) NOT NULL,
  id UUID NOT NULL,
  CONSTRAINT pk_purchase_order_items PRIMARY KEY (id), CONSTRAINT uq_purchase_order_items_id_organization UNIQUE (id, organization_id),
  CONSTRAINT fk_purchase_order_items_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id, organization_id) REFERENCES purchase_orders (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_purchase_order_items_product_id_products FOREIGN KEY(product_id, organization_id) REFERENCES products (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_order_items_variant_id_product_variants FOREIGN KEY(variant_id, organization_id, product_id) REFERENCES product_variants (id, organization_id, product_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_order_items_unit_id_units_of_measure FOREIGN KEY(unit_id, organization_id) REFERENCES units_of_measure (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_order_items_qty CHECK (quantity > 0 AND received_quantity >= 0 AND rejected_quantity >= 0 AND received_quantity + rejected_quantity <= quantity),
  CONSTRAINT ck_purchase_order_items_amounts CHECK (unit_price >= 0 AND discount_amount >= 0 AND tax_amount >= 0 AND line_total >= 0)
)
""",
    "CREATE INDEX ix_purchase_order_items_parent ON purchase_order_items (organization_id, purchase_order_id)",
    """
CREATE TABLE goods_receipts (
  organization_id UUID NOT NULL, branch_id UUID, purchase_order_id UUID NOT NULL, supplier_id UUID NOT NULL, warehouse_id UUID NOT NULL, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL,
  status VARCHAR(16) DEFAULT 'posted' NOT NULL, received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, received_by UUID NOT NULL, notes TEXT, override_reason TEXT,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_goods_receipts PRIMARY KEY (id), CONSTRAINT uq_goods_receipts_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_goods_receipts_org_number UNIQUE (organization_id, number), CONSTRAINT uq_goods_receipts_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_goods_receipts_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipts_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipts_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id, organization_id) REFERENCES purchase_orders (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipts_supplier_id_suppliers FOREIGN KEY(supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipts_warehouse_id_warehouses FOREIGN KEY(warehouse_id, organization_id) REFERENCES warehouses (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipts_received_by_users FOREIGN KEY(received_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_goods_receipts_status CHECK (status IN ('posted','cancelled'))
)
""",
    "CREATE INDEX ix_goods_receipts_org_order ON goods_receipts (organization_id, purchase_order_id, created_at)",
    """
CREATE TABLE supplier_bills (
  organization_id UUID NOT NULL, branch_id UUID, supplier_id UUID NOT NULL, purchase_order_id UUID, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL,
  supplier_invoice_number VARCHAR(80) NOT NULL, supplier_invoice_date DATE NOT NULL, due_date DATE, currency VARCHAR(3) NOT NULL, status VARCHAR(20) DEFAULT 'draft' NOT NULL,
  subtotal NUMERIC(18, 6) NOT NULL, discount_total NUMERIC(18, 6) NOT NULL, tax_total NUMERIC(18, 6) NOT NULL, additional_charges NUMERIC(18, 6) DEFAULT '0' NOT NULL, grand_total NUMERIC(18, 6) NOT NULL, paid_amount NUMERIC(18, 6) DEFAULT '0' NOT NULL,
  notes TEXT, created_by UUID NOT NULL, posted_at TIMESTAMP WITH TIME ZONE, cancelled_at TIMESTAMP WITH TIME ZONE,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_supplier_bills PRIMARY KEY (id), CONSTRAINT uq_supplier_bills_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_supplier_bills_org_number UNIQUE (organization_id, number), CONSTRAINT uq_supplier_bills_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_supplier_bills_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bills_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bills_supplier_id_suppliers FOREIGN KEY(supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bills_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id, organization_id) REFERENCES purchase_orders (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bills_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_supplier_bills_status CHECK (status IN ('draft','posted','partially_paid','paid','overdue','cancelled')),
  CONSTRAINT ck_supplier_bills_totals CHECK (subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND additional_charges >= 0 AND grand_total >= 0 AND paid_amount >= 0)
)
""",
    "CREATE INDEX ix_supplier_bills_org_status ON supplier_bills (organization_id, status, due_date)",
    "CREATE INDEX ix_supplier_bills_supplier_invoice ON supplier_bills (organization_id, supplier_id, supplier_invoice_number)",
    """
CREATE TABLE goods_receipt_items (
  organization_id UUID NOT NULL, goods_receipt_id UUID NOT NULL, purchase_order_item_id UUID NOT NULL, product_id UUID NOT NULL, variant_id UUID, warehouse_id UUID NOT NULL, location_id UUID, unit_id UUID NOT NULL,
  received_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL, rejected_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL, damaged_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL, missing_quantity NUMERIC(18, 4) DEFAULT '0' NOT NULL,
  batch_number VARCHAR(80), lot_number VARCHAR(80), expiry_date DATE, notes VARCHAR(1000), id UUID NOT NULL,
  CONSTRAINT pk_goods_receipt_items PRIMARY KEY (id), CONSTRAINT uq_goods_receipt_items_id_organization UNIQUE (id, organization_id),
  CONSTRAINT fk_goods_receipt_items_goods_receipt_id_goods_receipts FOREIGN KEY(goods_receipt_id, organization_id) REFERENCES goods_receipts (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_goods_receipt_items_purchase_order_item_id_purchase_orde_7a6d FOREIGN KEY(purchase_order_item_id, organization_id) REFERENCES purchase_order_items (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipt_items_product_id_products FOREIGN KEY(product_id, organization_id) REFERENCES products (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipt_items_variant_id_product_variants FOREIGN KEY(variant_id, organization_id, product_id) REFERENCES product_variants (id, organization_id, product_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipt_items_unit_id_units_of_measure FOREIGN KEY(unit_id, organization_id) REFERENCES units_of_measure (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_goods_receipt_items_location_id_warehouse_locations FOREIGN KEY(location_id, organization_id, warehouse_id) REFERENCES warehouse_locations (id, organization_id, warehouse_id) ON DELETE RESTRICT,
  CONSTRAINT ck_goods_receipt_items_qty CHECK (received_quantity >= 0 AND rejected_quantity >= 0 AND damaged_quantity >= 0 AND missing_quantity >= 0),
  CONSTRAINT ck_goods_receipt_items_nonempty CHECK (received_quantity + rejected_quantity + damaged_quantity + missing_quantity > 0)
)
""",
    "CREATE INDEX ix_goods_receipt_items_parent ON goods_receipt_items (organization_id, goods_receipt_id)",
    """
CREATE TABLE supplier_payments (
  organization_id UUID NOT NULL, branch_id UUID, supplier_id UUID NOT NULL, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL, status VARCHAR(16) DEFAULT 'posted' NOT NULL,
  payment_date DATE NOT NULL, currency VARCHAR(3) NOT NULL, amount NUMERIC(18, 6) NOT NULL, allocated_amount NUMERIC(18, 6) DEFAULT '0' NOT NULL,
  payment_method VARCHAR(40) NOT NULL, reference VARCHAR(120), notes TEXT, created_by UUID NOT NULL,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_supplier_payments PRIMARY KEY (id), CONSTRAINT uq_supplier_payments_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_supplier_payments_org_number UNIQUE (organization_id, number), CONSTRAINT uq_supplier_payments_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_supplier_payments_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_payments_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_payments_supplier_id_suppliers FOREIGN KEY(supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_payments_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_supplier_payments_amounts CHECK (amount > 0 AND allocated_amount >= 0 AND allocated_amount <= amount),
  CONSTRAINT ck_supplier_payments_status CHECK (status IN ('posted','reversed'))
)
""",
    "CREATE INDEX ix_supplier_payments_supplier ON supplier_payments (organization_id, supplier_id, payment_date)",
    """
CREATE TABLE supplier_bill_items (
  organization_id UUID NOT NULL, supplier_bill_id UUID NOT NULL, purchase_order_item_id UUID, product_id UUID NOT NULL, variant_id UUID,
  description_snapshot VARCHAR(240) NOT NULL, quantity NUMERIC(18, 4) NOT NULL, unit_price NUMERIC(18, 6) NOT NULL, discount_amount NUMERIC(18, 6) DEFAULT '0' NOT NULL,
  tax_rate NUMERIC(7, 4) DEFAULT '0' NOT NULL, tax_amount NUMERIC(18, 6) DEFAULT '0' NOT NULL, line_total NUMERIC(18, 6) NOT NULL, id UUID NOT NULL,
  CONSTRAINT pk_supplier_bill_items PRIMARY KEY (id),
  CONSTRAINT fk_supplier_bill_items_supplier_bill_id_supplier_bills FOREIGN KEY(supplier_bill_id, organization_id) REFERENCES supplier_bills (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_supplier_bill_items_purchase_order_item_id_purchase_order__8f22 FOREIGN KEY(purchase_order_item_id, organization_id) REFERENCES purchase_order_items (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bill_items_product_id_products FOREIGN KEY(product_id, organization_id) REFERENCES products (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_supplier_bill_items_variant_id_product_variants FOREIGN KEY(variant_id, organization_id, product_id) REFERENCES product_variants (id, organization_id, product_id) ON DELETE RESTRICT,
  CONSTRAINT ck_supplier_bill_items_amounts CHECK (quantity > 0 AND unit_price >= 0 AND line_total >= 0)
)
""",
    "CREATE INDEX ix_supplier_bill_items_parent ON supplier_bill_items (organization_id, supplier_bill_id)",
    """
CREATE TABLE supplier_payment_allocations (
  organization_id UUID NOT NULL, supplier_payment_id UUID NOT NULL, supplier_bill_id UUID NOT NULL, amount NUMERIC(18, 6) NOT NULL, id UUID NOT NULL,
  CONSTRAINT pk_supplier_payment_allocations PRIMARY KEY (id),
  CONSTRAINT fk_supplier_payment_allocations_supplier_payment_id_supplier__d6d6 FOREIGN KEY(supplier_payment_id, organization_id) REFERENCES supplier_payments (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_supplier_payment_allocations_supplier_bill_id_supplier_bi_0c2c FOREIGN KEY(supplier_bill_id, organization_id) REFERENCES supplier_bills (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT ck_supplier_payment_allocations_amount CHECK (amount > 0)
)
""",
    "CREATE INDEX ix_supplier_payment_allocations_bill ON supplier_payment_allocations (organization_id, supplier_bill_id)",
    """
CREATE TABLE purchase_returns (
  organization_id UUID NOT NULL, branch_id UUID, supplier_id UUID NOT NULL, purchase_order_id UUID NOT NULL, goods_receipt_id UUID, number VARCHAR(40) NOT NULL, idempotency_key VARCHAR(100) NOT NULL,
  status VARCHAR(16) DEFAULT 'posted' NOT NULL, return_date DATE NOT NULL, currency VARCHAR(3) NOT NULL, total_amount NUMERIC(18, 6) DEFAULT '0' NOT NULL, credit_note_number VARCHAR(80), reason TEXT, created_by UUID NOT NULL, posted_at TIMESTAMP WITH TIME ZONE,
  id UUID NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
  CONSTRAINT pk_purchase_returns PRIMARY KEY (id), CONSTRAINT uq_purchase_returns_id_organization UNIQUE (id, organization_id),
  CONSTRAINT uq_purchase_returns_org_number UNIQUE (organization_id, number), CONSTRAINT uq_purchase_returns_idempotency UNIQUE (organization_id, idempotency_key),
  CONSTRAINT fk_purchase_returns_organization_id_organizations FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_returns_branch_id_branches FOREIGN KEY(branch_id, organization_id) REFERENCES branches (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_returns_supplier_id_suppliers FOREIGN KEY(supplier_id, organization_id) REFERENCES suppliers (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_returns_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id, organization_id) REFERENCES purchase_orders (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_returns_goods_receipt_id_goods_receipts FOREIGN KEY(goods_receipt_id, organization_id) REFERENCES goods_receipts (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_returns_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_returns_status CHECK (status IN ('draft','posted','credited','cancelled')),
  CONSTRAINT ck_purchase_returns_total CHECK (total_amount >= 0)
)
""",
    "CREATE INDEX ix_purchase_returns_org_status ON purchase_returns (organization_id, status, created_at)",
    """
CREATE TABLE purchase_return_items (
  organization_id UUID NOT NULL, purchase_return_id UUID NOT NULL, purchase_order_item_id UUID NOT NULL, goods_receipt_item_id UUID, product_id UUID NOT NULL, variant_id UUID,
  warehouse_id UUID NOT NULL, location_id UUID, unit_id UUID NOT NULL, quantity NUMERIC(18, 4) NOT NULL, unit_price NUMERIC(18, 6) NOT NULL, line_total NUMERIC(18, 6) NOT NULL, reason VARCHAR(1000), id UUID NOT NULL,
  CONSTRAINT pk_purchase_return_items PRIMARY KEY (id),
  CONSTRAINT fk_purchase_return_items_purchase_return_id_purchase_returns FOREIGN KEY(purchase_return_id, organization_id) REFERENCES purchase_returns (id, organization_id) ON DELETE CASCADE,
  CONSTRAINT fk_purchase_return_items_purchase_order_item_id_purchase_ord_9f0d FOREIGN KEY(purchase_order_item_id, organization_id) REFERENCES purchase_order_items (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_goods_receipt_item_id_goods_receipt_4f93 FOREIGN KEY(goods_receipt_item_id, organization_id) REFERENCES goods_receipt_items (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_product_id_products FOREIGN KEY(product_id, organization_id) REFERENCES products (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_variant_id_product_variants FOREIGN KEY(variant_id, organization_id, product_id) REFERENCES product_variants (id, organization_id, product_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_unit_id_units_of_measure FOREIGN KEY(unit_id, organization_id) REFERENCES units_of_measure (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_warehouse_id_warehouses FOREIGN KEY(warehouse_id, organization_id) REFERENCES warehouses (id, organization_id) ON DELETE RESTRICT,
  CONSTRAINT fk_purchase_return_items_location_id_warehouse_locations FOREIGN KEY(location_id, organization_id, warehouse_id) REFERENCES warehouse_locations (id, organization_id, warehouse_id) ON DELETE RESTRICT,
  CONSTRAINT ck_purchase_return_items_amounts CHECK (quantity > 0 AND unit_price >= 0 AND line_total >= 0)
)
""",
    "CREATE INDEX ix_purchase_return_items_parent ON purchase_return_items (organization_id, purchase_return_id)",
)

_TABLES = (
    "purchase_return_items", "purchase_returns", "supplier_payment_allocations", "supplier_bill_items",
    "supplier_payments", "goods_receipt_items", "supplier_bills", "goods_receipts", "purchase_order_items",
    "purchase_requisition_items", "purchase_orders", "purchase_requisitions", "purchase_sequences",
)


def upgrade() -> None:
    for s in _S:
        op.execute(s)


def downgrade() -> None:
    for t in _TABLES:
        op.execute(f'DROP TABLE "{t}"')
