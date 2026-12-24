"""add sales invoice stock edit version

Revision ID: q6r7s8t9u0v1
Revises: p5q6r7s8t9u0
"""

from alembic import op
import sqlalchemy as sa


revision = "q6r7s8t9u0v1"
down_revision = "p5q6r7s8t9u0"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.add_column(
            sa.Column("stock_version", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade():
    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.drop_column("stock_version")