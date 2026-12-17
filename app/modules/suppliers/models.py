from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class Supplier(db.Model):
    __tablename__ = "suppliers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(200), nullable=False)
    contact_person = db.Column(db.String(150), nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    mobile = db.Column(db.String(50), nullable=True)
    email = db.Column(db.String(255), nullable=True)
    tax_number = db.Column(db.String(100), nullable=True, unique=True)
    address = db.Column(db.String(255), nullable=True)
    payment_terms = db.Column(db.String(255), nullable=True)
    credit_limit = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    opening_balance = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    transactions = db.relationship("SupplierTransaction", back_populates="supplier", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("length(code) > 0", name="ck_suppliers_code_not_empty"),
        CheckConstraint("length(name) > 0", name="ck_suppliers_name_not_empty"),
        CheckConstraint("credit_limit >= 0", name="ck_suppliers_credit_limit"),
        Index("ix_suppliers_is_active", "is_active"),
        Index("ix_suppliers_name", "name"),
    )


class SupplierTransaction(db.Model):
    __tablename__ = "supplier_transactions"

    id = db.Column(db.Integer, primary_key=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False)
    reference = db.Column(db.String(100), nullable=False)
    transaction_type = db.Column(db.String(30), nullable=False)
    source_type = db.Column(db.String(50), nullable=True)
    source_id = db.Column(db.Integer, nullable=True)
    debit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    credit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    description = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    supplier = db.relationship("Supplier", back_populates="transactions")
    created_by = db.relationship("User")

    __table_args__ = (
        UniqueConstraint("source_type", "source_id", "transaction_type", name="uq_supplier_transaction_source"),
        CheckConstraint("debit_amount >= 0 AND credit_amount >= 0", name="ck_supplier_transaction_amounts"),
        CheckConstraint("(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)", name="ck_supplier_transaction_direction"),
        Index("ix_supplier_transactions_supplier_id", "supplier_id"),
        Index("ix_supplier_transactions_created_at", "created_at"),
        Index("ix_supplier_transactions_source", "source_type", "source_id"),
    )
