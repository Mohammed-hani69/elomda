"""add supplier payment allocations and receipt balances

Revision ID: m2n3o4p5q6r7
Revises: l1m2n3o4p5q6
"""

from alembic import op
import sqlalchemy as sa


revision = "m2n3o4p5q6r7"
down_revision = "l1m2n3o4p5q6"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("supplier_payments") as batch_op:
        batch_op.add_column(sa.Column("balance_before", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("balance_after", sa.Numeric(18, 4), nullable=True))

    op.create_table(
        "supplier_payment_allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("purchase_invoice_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_supplier_payment_allocations_amount"),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["supplier_payments.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_invoice_id"],
            ["purchase_invoices.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "payment_id",
            "purchase_invoice_id",
            name="uq_supplier_payment_allocations_invoice",
        ),
    )
    op.create_index(
        "ix_supplier_payment_allocations_invoice_id",
        "supplier_payment_allocations",
        ["purchase_invoice_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_supplier_payment_allocations_invoice_id",
        table_name="supplier_payment_allocations",
    )
    op.drop_table("supplier_payment_allocations")

    with op.batch_alter_table("supplier_payments") as batch_op:
        batch_op.drop_column("balance_after")
        batch_op.drop_column("balance_before")
