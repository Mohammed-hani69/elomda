from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class Cashbox(db.Model):
    __tablename__ = "cashboxes"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(100), nullable=False)
    opening_balance = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (CheckConstraint("opening_balance >= 0", name="ck_cashboxes_opening_balance"),)


class BankAccount(db.Model):
    __tablename__ = "bank_accounts"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(150), nullable=False)
    bank_name = db.Column(db.String(150), nullable=True)
    account_number = db.Column(db.String(100), nullable=True)
    opening_balance = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class TreasuryVoucher(db.Model):
    __tablename__ = "treasury_vouchers"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    voucher_type = db.Column(db.String(20), nullable=False)
    party_type = db.Column(db.String(20), nullable=True)
    party_id = db.Column(db.Integer, nullable=True)
    invoice_type = db.Column(db.String(20), nullable=True)
    invoice_id = db.Column(db.Integer, nullable=True)
    cashbox_id = db.Column(db.Integer, db.ForeignKey("cashboxes.id", ondelete="RESTRICT"), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("bank_accounts.id", ondelete="RESTRICT"), nullable=True)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    description = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    cashbox = db.relationship("Cashbox")
    bank_account = db.relationship("BankAccount")
    created_by = db.relationship("User")

    __table_args__ = (
        CheckConstraint("voucher_type in ('receipt','payment')", name="ck_treasury_voucher_type"),
        CheckConstraint("amount > 0", name="ck_treasury_voucher_amount"),
        CheckConstraint("(cashbox_id is not null and bank_account_id is null) or (cashbox_id is null and bank_account_id is not null)", name="ck_treasury_voucher_destination"),
        Index("ix_treasury_vouchers_party", "party_type", "party_id"),
        Index("ix_treasury_vouchers_invoice", "invoice_type", "invoice_id"),
    )


class TreasuryTransfer(db.Model):
    __tablename__ = "treasury_transfers"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    from_type = db.Column(db.String(20), nullable=False)
    from_id = db.Column(db.Integer, nullable=False)
    to_type = db.Column(db.String(20), nullable=False)
    to_id = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    created_by = db.relationship("User")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_treasury_transfers_amount"),
        CheckConstraint("from_type in ('cashbox','bank') and to_type in ('cashbox','bank')", name="ck_treasury_transfers_type"),
    )
