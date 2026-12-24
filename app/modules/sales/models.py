from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class Quotation(db.Model):
    __tablename__ = "quotations"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    valid_until = db.Column(db.DateTime(timezone=True), nullable=True)
    walk_in_name = db.Column(db.String(200), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    customer = db.relationship("Customer")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")

    @property
    def display_name(self):
        return self.walk_in_name or self.customer.name


class QuotationItem(db.Model):
    __tablename__ = "quotation_items"

    id = db.Column(db.Integer, primary_key=True)
    quotation_id = db.Column(db.Integer, db.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    unit_price = db.Column(db.Numeric(18, 4), nullable=False)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)

    quotation = db.relationship("Quotation", backref="items")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_quotation_items_quantity"),)


class SalesOrder(db.Model):
    __tablename__ = "sales_orders"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    quotation_id = db.Column(db.Integer, db.ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    quotation = db.relationship("Quotation")
    customer = db.relationship("Customer")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class SalesOrderItem(db.Model):
    __tablename__ = "sales_order_items"

    id = db.Column(db.Integer, primary_key=True)
    sales_order_id = db.Column(db.Integer, db.ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    invoiced_quantity = db.Column(db.Numeric(18, 6), nullable=False, default=0)
    unit_price = db.Column(db.Numeric(18, 4), nullable=False)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)

    sales_order = db.relationship("SalesOrder", backref="items")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sales_order_items_quantity"),
        CheckConstraint("invoiced_quantity >= 0 AND invoiced_quantity <= quantity", name="ck_sales_order_items_invoiced"),
    )


class SalesInvoice(db.Model):
    __tablename__ = "sales_invoices"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    sales_order_id = db.Column(db.Integer, db.ForeignKey("sales_orders.id", ondelete="SET NULL"), nullable=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    payment_type = db.Column(db.String(10), nullable=False)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    subtotal = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    paid_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    cashbox_id = db.Column(db.Integer, db.ForeignKey("cashboxes.id", ondelete="RESTRICT"), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=True)
    wallet_account_id = db.Column(db.Integer, db.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=True)
    payment_method = db.Column(db.String(30), nullable=True)
    treasury_voucher_id = db.Column(db.Integer, db.ForeignKey("treasury_vouchers.id", ondelete="RESTRICT"), nullable=True, unique=True)
    cost_total = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    gross_profit = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    due_date = db.Column(db.DateTime(timezone=True), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)
    walk_in_name = db.Column(db.String(200), nullable=True)
    approval_version = db.Column(db.Integer, nullable=False, default=0)
    stock_version = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    sales_order = db.relationship("SalesOrder")
    customer = db.relationship("Customer")
    warehouse = db.relationship("Warehouse")
    cashbox = db.relationship("Cashbox")
    bank_account = db.relationship("BankAccount")
    wallet_account = db.relationship("WalletAccount")
    treasury_voucher = db.relationship("TreasuryVoucher")
    created_by = db.relationship("User")

    @property
    def display_name(self):
        return self.walk_in_name or self.customer.name

    __table_args__ = (
        CheckConstraint("payment_type in ('cash','credit','partial')", name="ck_sales_invoices_payment_type"),
        CheckConstraint("paid_amount >= 0", name="ck_sales_invoices_paid_amount"),
    )


class SalesInvoiceItem(db.Model):
    __tablename__ = "sales_invoice_items"

    id = db.Column(db.Integer, primary_key=True)
    sales_invoice_id = db.Column(db.Integer, db.ForeignKey("sales_invoices.id", ondelete="CASCADE"), nullable=False)
    sales_order_item_id = db.Column(db.Integer, db.ForeignKey("sales_order_items.id", ondelete="SET NULL"), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    unit_price = db.Column(db.Numeric(18, 4), nullable=False)
    unit_cost = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)
    cost_total = db.Column(db.Numeric(18, 4), nullable=False, default=0)

    sales_invoice = db.relationship("SalesInvoice", backref="items")
    sales_order_item = db.relationship("SalesOrderItem")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_sales_invoice_items_quantity"),)


class CustomerPayment(db.Model):
    __tablename__ = "customer_payments"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    sales_invoice_id = db.Column(db.Integer, db.ForeignKey("sales_invoices.id", ondelete="SET NULL"), nullable=True)
    treasury_voucher_id = db.Column(db.Integer, db.ForeignKey("treasury_vouchers.id", ondelete="RESTRICT"), nullable=True, unique=True)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    balance_before = db.Column(db.Numeric(18, 4), nullable=True)
    balance_after = db.Column(db.Numeric(18, 4), nullable=True)
    payment_method = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    notes = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    payment_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    customer = db.relationship("Customer")
    sales_invoice = db.relationship("SalesInvoice")
    treasury_voucher = db.relationship("TreasuryVoucher")
    allocations = db.relationship("CustomerPaymentAllocation", back_populates="payment", cascade="all, delete-orphan")
    created_by = db.relationship("User")

    __table_args__ = (CheckConstraint("amount > 0", name="ck_customer_payments_amount"),)


class CustomerPaymentAllocation(db.Model):
    __tablename__ = "customer_payment_allocations"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("customer_payments.id", ondelete="CASCADE"), nullable=False)
    sales_invoice_id = db.Column(db.Integer, db.ForeignKey("sales_invoices.id", ondelete="RESTRICT"), nullable=False)
    amount = db.Column(db.Numeric(18, 4), nullable=False)

    payment = db.relationship("CustomerPayment", back_populates="allocations")
    sales_invoice = db.relationship("SalesInvoice")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_customer_payment_allocations_amount"),
        UniqueConstraint("payment_id", "sales_invoice_id", name="uq_customer_payment_allocations_invoice"),
        Index("ix_customer_payment_allocations_invoice_id", "sales_invoice_id"),
    )


class SalesReturn(db.Model):
    __tablename__ = "sales_returns"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    sales_invoice_id = db.Column(db.Integer, db.ForeignKey("sales_invoices.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    reason = db.Column(db.String(255), nullable=True)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    sales_invoice = db.relationship("SalesInvoice")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class SalesReturnLine(db.Model):
    __tablename__ = "sales_return_lines"

    id = db.Column(db.Integer, primary_key=True)
    sales_return_id = db.Column(db.Integer, db.ForeignKey("sales_returns.id", ondelete="CASCADE"), nullable=False)
    sales_invoice_item_id = db.Column(db.Integer, db.ForeignKey("sales_invoice_items.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    unit_price = db.Column(db.Numeric(18, 4), nullable=False)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)
    stock_condition = db.Column(db.String(20), nullable=False, default="good")

    sales_return = db.relationship("SalesReturn", backref="lines")
    sales_invoice_item = db.relationship("SalesInvoiceItem")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sales_return_lines_quantity"),
        CheckConstraint("stock_condition in ('good','damaged','inspection')", name="ck_sales_return_lines_condition"),
    )
