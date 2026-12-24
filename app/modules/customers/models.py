from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class CustomerCategory(db.Model):
    __tablename__ = "customer_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    customers = db.relationship("Customer", back_populates="category")

    __table_args__ = (CheckConstraint("length(name) > 0", name="ck_customer_categories_name"),)


class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(200), nullable=False)
    customer_type = db.Column(db.String(30), nullable=False)
    company_name = db.Column(db.String(200), nullable=True)
    contact_person = db.Column(db.String(150), nullable=True)
    phone = db.Column(db.String(50), nullable=True)
    mobile = db.Column(db.String(50), nullable=True)
    email = db.Column(db.String(255), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    tax_number = db.Column(db.String(100), nullable=True, unique=True)
    price_group = db.Column(db.String(100), nullable=True)
    credit_limit = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    payment_terms = db.Column(db.String(255), nullable=True)
    payment_days = db.Column(db.Integer, nullable=False, default=0)
    opening_balance = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    category_id = db.Column(db.Integer, db.ForeignKey("customer_categories.id", ondelete="SET NULL"), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_walk_in = db.Column(db.Boolean, nullable=False, default=False)
    normalized_name = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    category = db.relationship("CustomerCategory", back_populates="customers")
    transactions = db.relationship("CustomerTransaction", back_populates="customer", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("length(code) > 0", name="ck_customers_code_not_empty"),
        CheckConstraint("length(name) > 0", name="ck_customers_name_not_empty"),
        CheckConstraint("customer_type in ('hotel','restaurant','company','individual','other')", name="ck_customers_type"),
        CheckConstraint("credit_limit >= 0", name="ck_customers_credit_limit"),
        CheckConstraint("payment_days >= 0", name="ck_customers_payment_days"),
        Index("ix_customers_category_id", "category_id"),
        Index("ix_customers_is_active", "is_active"),
        Index("ix_customers_name", "name"),
    )


class CustomerTransaction(db.Model):
    __tablename__ = "customer_transactions"

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False)
    reference = db.Column(db.String(100), nullable=False)
    transaction_type = db.Column(db.String(30), nullable=False)
    source_type = db.Column(db.String(50), nullable=True)
    source_id = db.Column(db.Integer, nullable=True)
    debit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    credit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    description = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    customer = db.relationship("Customer", back_populates="transactions")
    created_by = db.relationship("User")

    __table_args__ = (
        UniqueConstraint("source_type", "source_id", "transaction_type", name="uq_customer_transaction_source"),
        CheckConstraint("debit_amount >= 0 AND credit_amount >= 0", name="ck_customer_transaction_amounts"),
        CheckConstraint("(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)", name="ck_customer_transaction_direction"),
        Index("ix_customer_transactions_customer_id", "customer_id"),
        Index("ix_customer_transactions_created_at", "created_at"),
        Index("ix_customer_transactions_source", "source_type", "source_id"),
    )
