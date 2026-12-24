"""add sales invoice approval version

Revision ID: t9u0v1w2x3y4
Revises: s8t9u0v1w2x3
"""

from alembic import op
import sqlalchemy as sa


revision = "t9u0v1w2x3y4"
down_revision = "s8t9u0v1w2x3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.add_column(
            sa.Column("approval_version", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade():
    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.drop_column("approval_version")
