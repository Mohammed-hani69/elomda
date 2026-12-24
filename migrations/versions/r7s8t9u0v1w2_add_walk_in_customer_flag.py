"""add walk-in customer flag

Revision ID: r7s8t9u0v1w2
Revises: q6r7s8t9u0v1
"""

from alembic import op
import sqlalchemy as sa


revision = "r7s8t9u0v1w2"
down_revision = "q6r7s8t9u0v1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(
            sa.Column("is_walk_in", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_index("ix_customers_is_walk_in", ["is_walk_in"])


def downgrade():
    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_index("ix_customers_is_walk_in")
        batch_op.drop_column("is_walk_in")
