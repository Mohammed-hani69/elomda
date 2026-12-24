from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    extra_expenses = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    supplier = db.relationship("Supplier")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class PurchaseOrderItem(db.Model):
    __tablename__ = "purchase_order_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_order_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    received_quantity = db.Column(db.Numeric(18, 6), nullable=False, default=0)
    unit_cost = db.Column(db.Numeric(18, 4), nullable=False)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)

    purchase_order = db.relationship("PurchaseOrder", backref="items")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_purchase_order_items_quantity"),
        CheckConstraint("received_quantity >= 0 AND received_quantity <= quantity", name="ck_purchase_order_items_received"),
    )


class PurchaseInvoice(db.Model):
    __tablename__ = "purchase_invoices"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    purchase_order_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    payment_type = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    extra_expenses = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    subtotal = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    paid_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    cashbox_id = db.Column(db.Integer, db.ForeignKey("cashboxes.id", ondelete="RESTRICT"), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=True)
    wallet_account_id = db.Column(db.Integer, db.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=True)
    payment_method = db.Column(db.String(30), nullable=True)
    treasury_voucher_id = db.Column(db.Integer, db.ForeignKey("treasury_vouchers.id", ondelete="RESTRICT"), nullable=True, unique=True)
    invoice_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    due_date = db.Column(db.DateTime(timezone=True), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    approval_version = db.Column(db.Integer, nullable=False, default=0)
    previous_purchase_order_status = db.Column(db.String(20), nullable=True)
    previous_purchase_order_approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    purchase_order = db.relationship("PurchaseOrder")
    supplier = db.relationship("Supplier")
    warehouse = db.relationship("Warehouse")
    cashbox = db.relationship("Cashbox")
    bank_account = db.relationship("BankAccount")
    wallet_account = db.relationship("WalletAccount")
    treasury_voucher = db.relationship("TreasuryVoucher")
    created_by = db.relationship("User")

    __table_args__ = (
        CheckConstraint("payment_type in ('cash','credit')", name="ck_purchase_invoices_payment_type"),
        CheckConstraint("paid_amount >= 0", name="ck_purchase_invoices_paid_amount"),
    )


class PurchaseInvoiceItem(db.Model):
    __tablename__ = "purchase_invoice_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_invoice_id = db.Column(db.Integer, db.ForeignKey("purchase_invoices.id", ondelete="CASCADE"), nullable=False)
    purchase_order_item_id = db.Column(db.Integer, db.ForeignKey("purchase_order_items.id", ondelete="SET NULL"), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    received_quantity = db.Column(db.Numeric(18, 6), nullable=False, default=0)
    unit_cost = db.Column(db.Numeric(18, 4), nullable=False)
    discount_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)
    sale_price = db.Column(db.Numeric(18, 4), nullable=True)
    minimum_stock = db.Column(db.Numeric(18, 6), nullable=True)
    previous_product_cost_price = db.Column(db.Numeric(18, 4), nullable=True)
    approved_product_cost_price = db.Column(db.Numeric(18, 4), nullable=True)
    previous_product_sale_price = db.Column(db.Numeric(18, 4), nullable=True)
    previous_product_minimum_stock = db.Column(db.Numeric(18, 6), nullable=True)
    previous_product_is_published = db.Column(db.Boolean, nullable=True)

    purchase_invoice = db.relationship("PurchaseInvoice", backref="items")
    purchase_order_item = db.relationship("PurchaseOrderItem")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    @property
    def base_unit_cost(self):
        if self.unit_id == self.product.base_unit_id:
            return self.unit_cost
        product_unit = next(
            (unit for unit in self.product.product_units if unit.unit_id == self.unit_id),
            None,
        )
        if product_unit is None:
            return self.unit_cost
        return self.unit_cost / product_unit.conversion_factor

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_purchase_invoice_items_quantity"),
        CheckConstraint("received_quantity >= 0 AND received_quantity <= quantity", name="ck_purchase_invoice_items_received"),
    )


class GoodsReceiving(db.Model):
    __tablename__ = "goods_receiving"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    purchase_invoice_id = db.Column(db.Integer, db.ForeignKey("purchase_invoices.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    received_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    purchase_invoice = db.relationship("PurchaseInvoice")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class GoodsReceivingLine(db.Model):
    __tablename__ = "goods_receiving_lines"

    id = db.Column(db.Integer, primary_key=True)
    goods_receiving_id = db.Column(db.Integer, db.ForeignKey("goods_receiving.id", ondelete="CASCADE"), nullable=False)
    purchase_invoice_item_id = db.Column(db.Integer, db.ForeignKey("purchase_invoice_items.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)

    goods_receiving = db.relationship("GoodsReceiving", backref="lines")
    purchase_invoice_item = db.relationship("PurchaseInvoiceItem")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_goods_receiving_lines_quantity"),)


class PurchaseReturn(db.Model):
    __tablename__ = "purchase_returns"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    purchase_invoice_id = db.Column(db.Integer, db.ForeignKey("purchase_invoices.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    reason = db.Column(db.String(255), nullable=True)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    purchase_invoice = db.relationship("PurchaseInvoice")
    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class PurchaseReturnLine(db.Model):
    __tablename__ = "purchase_return_lines"

    id = db.Column(db.Integer, primary_key=True)
    purchase_return_id = db.Column(db.Integer, db.ForeignKey("purchase_returns.id", ondelete="CASCADE"), nullable=False)
    purchase_invoice_item_id = db.Column(db.Integer, db.ForeignKey("purchase_invoice_items.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    unit_cost = db.Column(db.Numeric(18, 4), nullable=False)
    line_total = db.Column(db.Numeric(18, 4), nullable=False)
    stock_condition = db.Column(db.String(20), nullable=False, default="good")

    purchase_return = db.relationship("PurchaseReturn", backref="lines")
    purchase_invoice_item = db.relationship("PurchaseInvoiceItem")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_purchase_return_lines_quantity"),
        CheckConstraint("stock_condition in ('good','damaged','inspection')", name="ck_purchase_return_lines_condition"),
    )


class SupplierPayment(db.Model):
    __tablename__ = "supplier_payments"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    purchase_invoice_id = db.Column(db.Integer, db.ForeignKey("purchase_invoices.id", ondelete="SET NULL"), nullable=True)
    cashbox_id = db.Column(db.Integer, db.ForeignKey("cashboxes.id", ondelete="RESTRICT"), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=True)
    wallet_account_id = db.Column(db.Integer, db.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=True)
    treasury_voucher_id = db.Column(db.Integer, db.ForeignKey("treasury_vouchers.id", ondelete="RESTRICT"), nullable=True, unique=True)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    balance_before = db.Column(db.Numeric(18, 4), nullable=True)
    balance_after = db.Column(db.Numeric(18, 4), nullable=True)
    payment_method = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    notes = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    payment_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    supplier = db.relationship("Supplier")
    purchase_invoice = db.relationship("PurchaseInvoice")
    cashbox = db.relationship("Cashbox")
    bank_account = db.relationship("BankAccount")
    wallet_account = db.relationship("WalletAccount")
    treasury_voucher = db.relationship("TreasuryVoucher")
    created_by = db.relationship("User")
    allocations = db.relationship(
        "SupplierPaymentAllocation",
        back_populates="payment",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_supplier_payments_amount"),
        CheckConstraint(
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is not null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is not null)",
            name="ck_supplier_payments_destination",
        ),
    )


class SupplierPaymentAllocation(db.Model):
    __tablename__ = "supplier_payment_allocations"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(
        db.Integer,
        db.ForeignKey("supplier_payments.id", ondelete="CASCADE"),
        nullable=False,
    )
    purchase_invoice_id = db.Column(
        db.Integer,
        db.ForeignKey("purchase_invoices.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount = db.Column(db.Numeric(18, 4), nullable=False)

    payment = db.relationship("SupplierPayment", back_populates="allocations")
    purchase_invoice = db.relationship("PurchaseInvoice")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_supplier_payment_allocations_amount"),
        UniqueConstraint(
            "payment_id",
            "purchase_invoice_id",
            name="uq_supplier_payment_allocations_invoice",
        ),
        Index("ix_supplier_payment_allocations_invoice_id", "purchase_invoice_id"),
    )


class PurchasePriceHistory(db.Model):
    __tablename__ = "purchase_price_history"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    unit_cost = db.Column(db.Numeric(18, 4), nullable=False)
    purchase_invoice_id = db.Column(db.Integer, db.ForeignKey("purchase_invoices.id", ondelete="RESTRICT"), nullable=False)
    approval_version = db.Column(db.Integer, nullable=False, default=1)
    previous_cost_price = db.Column(db.Numeric(18, 4), nullable=True)
    previous_sale_price = db.Column(db.Numeric(18, 4), nullable=True)
    previous_minimum_stock = db.Column(db.Numeric(18, 6), nullable=True)
    previous_is_published = db.Column(db.Boolean, nullable=True)
    approved_cost_price = db.Column(db.Numeric(18, 4), nullable=True)
    approved_sale_price = db.Column(db.Numeric(18, 4), nullable=True)
    approved_minimum_stock = db.Column(db.Numeric(18, 6), nullable=True)
    approved_is_published = db.Column(db.Boolean, nullable=True)
    purchased_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    product = db.relationship("Product")
    supplier = db.relationship("Supplier")
    unit = db.relationship("Unit")
    purchase_invoice = db.relationship("PurchaseInvoice")

    __table_args__ = (CheckConstraint("unit_cost >= 0", name="ck_purchase_price_history_cost"),)
