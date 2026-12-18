"""add customer payment allocations and receipt links

Revision ID: j9k0l1m2n3o4
Revises: i8j9k0l1m2n3
"""

from alembic import op
import sqlalchemy as sa


revision = "j9k0l1m2n3o4"
down_revision = "i8j9k0l1m2n3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("customer_payments") as batch_op:
        batch_op.add_column(sa.Column("treasury_voucher_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("balance_before", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("balance_after", sa.Numeric(18, 4), nullable=True))
        batch_op.create_foreign_key(
            "fk_customer_payments_treasury_voucher_id",
            "treasury_vouchers",
            ["treasury_voucher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_customer_payments_treasury_voucher_id",
            ["treasury_voucher_id"],
        )

    op.create_table(
        "customer_payment_allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("sales_invoice_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_customer_payment_allocations_amount"),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["customer_payments.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sales_invoice_id"],
            ["sales_invoices.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "payment_id",
            "sales_invoice_id",
            name="uq_customer_payment_allocations_invoice",
        ),
    )
    op.create_index(
        "ix_customer_payment_allocations_invoice_id",
        "customer_payment_allocations",
        ["sales_invoice_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_customer_payment_allocations_invoice_id",
        table_name="customer_payment_allocations",
    )
    op.drop_table("customer_payment_allocations")

    with op.batch_alter_table("customer_payments") as batch_op:
        batch_op.drop_constraint("uq_customer_payments_treasury_voucher_id", type_="unique")
        batch_op.drop_constraint("fk_customer_payments_treasury_voucher_id", type_="foreignkey")
        batch_op.drop_column("balance_after")
        batch_op.drop_column("balance_before")
        batch_op.drop_column("treasury_voucher_id")
