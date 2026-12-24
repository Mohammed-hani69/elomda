"""expand purchase price history with approval snapshots

Revision ID: u0v1w2x3y4z5
Revises: t9u0v1w2x3y4
"""

from alembic import op
import sqlalchemy as sa


revision = "u0v1w2x3y4z5"
down_revision = "t9u0v1w2x3y4"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("purchase_price_history") as batch_op:
        batch_op.add_column(sa.Column("approval_version", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("previous_cost_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("previous_sale_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("previous_minimum_stock", sa.Numeric(18, 6), nullable=True))
        batch_op.add_column(sa.Column("previous_is_published", sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column("approved_cost_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("approved_sale_price", sa.Numeric(18, 4), nullable=True))
        batch_op.add_column(sa.Column("approved_minimum_stock", sa.Numeric(18, 6), nullable=True))
        batch_op.add_column(sa.Column("approved_is_published", sa.Boolean(), nullable=True))


def downgrade():
    with op.batch_alter_table("purchase_price_history") as batch_op:
        batch_op.drop_column("approved_is_published")
        batch_op.drop_column("approved_minimum_stock")
        batch_op.drop_column("approved_sale_price")
        batch_op.drop_column("approved_cost_price")
        batch_op.drop_column("previous_is_published")
        batch_op.drop_column("previous_minimum_stock")
        batch_op.drop_column("previous_sale_price")
        batch_op.drop_column("previous_cost_price")
        batch_op.drop_column("approval_version")
