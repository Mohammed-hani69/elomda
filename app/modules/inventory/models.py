from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class StockBalance(db.Model):
    __tablename__ = "stock_balances"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    available_quantity = db.Column(db.Numeric(18, 6), nullable=False, default=0)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    product = db.relationship("Product")
    warehouse = db.relationship("Warehouse")

    __table_args__ = (
        UniqueConstraint("product_id", "warehouse_id", name="uq_stock_balances_product_warehouse"),
        CheckConstraint("available_quantity >= 0", name="ck_stock_balances_available"),
        Index("ix_stock_balances_warehouse_id", "warehouse_id"),
    )


class StockMovement(db.Model):
    __tablename__ = "stock_movements"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    movement_type = db.Column(db.String(30), nullable=False)
    direction = db.Column(db.String(3), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    base_quantity = db.Column(db.Numeric(18, 6), nullable=False)
    source_type = db.Column(db.String(50), nullable=False)
    source_id = db.Column(db.Integer, nullable=True)
    idempotency_key = db.Column(db.String(100), nullable=False, unique=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    is_approved = db.Column(db.Boolean, nullable=False, default=True)
    reversal_of_id = db.Column(db.Integer, db.ForeignKey("stock_movements.id", ondelete="RESTRICT"), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    product = db.relationship("Product")
    warehouse = db.relationship("Warehouse")
    unit = db.relationship("Unit")
    created_by = db.relationship("User")
    reversal_of = db.relationship("StockMovement", remote_side=[id])

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_stock_movements_quantity"),
        CheckConstraint("base_quantity > 0", name="ck_stock_movements_base_quantity"),
        CheckConstraint("direction in ('in','out')", name="ck_stock_movements_direction"),
        Index("ix_stock_movements_product_warehouse", "product_id", "warehouse_id"),
        Index("ix_stock_movements_created_at", "created_at"),
        Index("ix_stock_movements_source", "source_type", "source_id"),
    )


class OpeningBalance(db.Model):
    __tablename__ = "opening_balances"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class OpeningBalanceLine(db.Model):
    __tablename__ = "opening_balance_lines"

    id = db.Column(db.Integer, primary_key=True)
    opening_balance_id = db.Column(db.Integer, db.ForeignKey("opening_balances.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)

    opening_balance = db.relationship("OpeningBalance", backref="lines")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (CheckConstraint("quantity >= 0", name="ck_opening_balance_lines_quantity"),)


class StockTransfer(db.Model):
    __tablename__ = "stock_transfers"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    from_warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    to_warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    from_warehouse = db.relationship("Warehouse", foreign_keys=[from_warehouse_id])
    to_warehouse = db.relationship("Warehouse", foreign_keys=[to_warehouse_id])
    created_by = db.relationship("User")

    __table_args__ = (CheckConstraint("from_warehouse_id != to_warehouse_id", name="ck_stock_transfers_distinct"),)


class StockTransferLine(db.Model):
    __tablename__ = "stock_transfer_lines"

    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey("stock_transfers.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)

    transfer = db.relationship("StockTransfer", backref="lines")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_stock_transfer_lines_quantity"),)


class StockAdjustment(db.Model):
    __tablename__ = "stock_adjustments"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class StockAdjustmentLine(db.Model):
    __tablename__ = "stock_adjustment_lines"

    id = db.Column(db.Integer, primary_key=True)
    adjustment_id = db.Column(db.Integer, db.ForeignKey("stock_adjustments.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity_delta = db.Column(db.Numeric(18, 6), nullable=False)

    adjustment = db.relationship("StockAdjustment", backref="lines")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (CheckConstraint("quantity_delta != 0", name="ck_stock_adjustment_lines_delta"),)


class Stocktake(db.Model):
    __tablename__ = "stocktakes"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    warehouse = db.relationship("Warehouse")
    created_by = db.relationship("User")


class StocktakeLine(db.Model):
    __tablename__ = "stocktake_lines"

    id = db.Column(db.Integer, primary_key=True)
    stocktake_id = db.Column(db.Integer, db.ForeignKey("stocktakes.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    system_quantity = db.Column(db.Numeric(18, 6), nullable=False)
    counted_quantity = db.Column(db.Numeric(18, 6), nullable=False)

    stocktake = db.relationship("Stocktake", backref="lines")
    product = db.relationship("Product")
    unit = db.relationship("Unit")

    __table_args__ = (
        UniqueConstraint("stocktake_id", "product_id", name="uq_stocktake_line_product"),
        CheckConstraint("system_quantity >= 0 AND counted_quantity >= 0", name="ck_stocktake_quantities"),
    )


class DamagedStock(db.Model):
    __tablename__ = "damaged_stocks"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    warehouse_id = db.Column(db.Integer, db.ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    quantity = db.Column(db.Numeric(18, 6), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="posted")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    warehouse = db.relationship("Warehouse")
    product = db.relationship("Product")
    unit = db.relationship("Unit")
    created_by = db.relationship("User")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_damaged_stocks_quantity"),)
