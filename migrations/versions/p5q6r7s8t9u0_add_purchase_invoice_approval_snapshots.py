"""add purchase invoice approval snapshots

Revision ID: p5q6r7s8t9u0
Revises: o4p5q6r7s8t9
"""

from alembic import op
import sqlalchemy as sa


revision = "p5q6r7s8t9u0"
down_revision = "o4p5q6r7s8t9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("purchase_invoices") as batch_op:
        batch_op.add_column(sa.Column("approval_version", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("previous_purchase_order_status", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("previous_purchase_order_approved_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("purchase_invoice_items") as batch_op:
        batch_op.add_column(sa.Column("sale_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("minimum_stock", sa.Numeric(18, 6), nullable=True))
        batch_op.add_column(sa.Column("previous_product_cost_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("approved_product_cost_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("previous_product_sale_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("previous_product_minimum_stock", sa.Numeric(18, 6), nullable=True))
        batch_op.add_column(sa.Column("previous_product_is_published", sa.Boolean(), nullable=True))


def downgrade():
    with op.batch_alter_table("purchase_invoice_items") as batch_op:
        batch_op.drop_column("previous_product_is_published")
        batch_op.drop_column("previous_product_minimum_stock")
        batch_op.drop_column("previous_product_sale_price")
        batch_op.drop_column("approved_product_cost_price")
        batch_op.drop_column("previous_product_cost_price")
        batch_op.drop_column("minimum_stock")
        batch_op.drop_column("sale_price")

    with op.batch_alter_table("purchase_invoices") as batch_op:
        batch_op.drop_column("previous_purchase_order_approved_at")
        batch_op.drop_column("previous_purchase_order_status")
        batch_op.drop_column("approval_version")