from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class ExpenseCategory(db.Model):
    __tablename__ = "expense_categories"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(150), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    account = db.relationship("Account")


class Expense(db.Model):
    __tablename__ = "expenses"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    category_id = db.Column(db.Integer, db.ForeignKey("expense_categories.id", ondelete="RESTRICT"), nullable=True)
    expense_account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=True)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    tax_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(18, 4), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="draft")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    expense_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    category = db.relationship("ExpenseCategory")
    expense_account = db.relationship("Account")
    created_by = db.relationship("User")

    __table_args__ = (
        CheckConstraint("amount >= 0 AND tax_amount >= 0 AND total_amount >= 0", name="ck_expenses_amounts"),
        Index("ix_expenses_category_id", "category_id"),
    )


class ExpensePayment(db.Model):
    __tablename__ = "expense_payments"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    expense_id = db.Column(db.Integer, db.ForeignKey("expenses.id", ondelete="RESTRICT"), nullable=False)
    cashbox_id = db.Column(db.Integer, db.ForeignKey("cashboxes.id", ondelete="RESTRICT"), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=True)
    wallet_account_id = db.Column(db.Integer, db.ForeignKey("wallet_accounts.id", ondelete="RESTRICT"), nullable=True)
    treasury_voucher_id = db.Column(db.Integer, db.ForeignKey("treasury_vouchers.id", ondelete="RESTRICT"), nullable=True, unique=True)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default="cash")
    status = db.Column(db.String(20), nullable=False, default="draft")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    payment_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    expense = db.relationship("Expense", backref="payments")
    cashbox = db.relationship("Cashbox")
    bank_account = db.relationship("BankAccount")
    wallet_account = db.relationship("WalletAccount")
    treasury_voucher = db.relationship("TreasuryVoucher")
    created_by = db.relationship("User")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expense_payments_amount"),
        CheckConstraint(
            "(cashbox_id is not null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is not null)",
            name="ck_expense_payments_destination",
        ),
    )
