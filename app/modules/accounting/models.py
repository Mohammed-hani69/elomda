from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class Account(db.Model):
    __tablename__ = "accounts"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(150), nullable=False)
    account_type = db.Column(db.String(30), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    normal_balance = db.Column(db.String(6), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    parent = db.relationship("Account", remote_side=[id], back_populates="children")
    children = db.relationship("Account", back_populates="parent")
    journal_lines = db.relationship("JournalEntryLine", back_populates="account")

    __table_args__ = (
        CheckConstraint("length(code) > 0", name="ck_accounts_code"),
        CheckConstraint("normal_balance in ('debit','credit')", name="ck_accounts_normal_balance"),
        Index("ix_accounts_parent_id", "parent_id"),
    )


class JournalEntry(db.Model):
    __tablename__ = "journal_entries"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    source_type = db.Column(db.String(50), nullable=False)
    source_id = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="draft")
    reversal_of_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    entry_date = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    lines = db.relationship("JournalEntryLine", back_populates="journal_entry", cascade="all, delete-orphan")
    reversal_of = db.relationship("JournalEntry", remote_side=[id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])

    __table_args__ = (
        UniqueConstraint("source_type", "source_id", name="uq_journal_entry_source"),
        Index("ix_journal_entries_source", "source_type", "source_id"),
        Index("ix_journal_entries_status", "status"),
    )


class JournalEntryLine(db.Model):
    __tablename__ = "journal_entry_lines"

    id = db.Column(db.Integer, primary_key=True)
    journal_entry_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    debit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    credit_amount = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    description = db.Column(db.String(255), nullable=True)

    journal_entry = db.relationship("JournalEntry", back_populates="lines")
    account = db.relationship("Account", back_populates="journal_lines")

    __table_args__ = (
        CheckConstraint("debit_amount >= 0 AND credit_amount >= 0", name="ck_journal_line_amounts"),
        CheckConstraint("(debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0)", name="ck_journal_line_direction"),
        Index("ix_journal_entry_lines_account", "account_id"),
    )
