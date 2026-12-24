"""normalize walk-in customers and invoice names

Revision ID: s8t9u0v1w2x3
Revises: r7s8t9u0v1w2
"""

from alembic import op
import sqlalchemy as sa


revision = "s8t9u0v1w2x3"
down_revision = "r7s8t9u0v1w2"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(sa.Column("normalized_name", sa.String(length=200), nullable=True))
        batch_op.create_index("ix_customers_normalized_name", ["normalized_name"])

    with op.batch_alter_table("quotations") as batch_op:
        batch_op.add_column(sa.Column("walk_in_name", sa.String(length=200), nullable=True))

    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.add_column(sa.Column("walk_in_name", sa.String(length=200), nullable=True))


def downgrade():
    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.drop_column("walk_in_name")

    with op.batch_alter_table("quotations") as batch_op:
        batch_op.drop_column("walk_in_name")

    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_index("ix_customers_normalized_name")
        batch_op.drop_column("normalized_name")
