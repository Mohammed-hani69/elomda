"""publish products after purchase approval

Revision ID: o4p5q6r7s8t9
Revises: n3o4p5q6r7s8
"""

from alembic import op
import sqlalchemy as sa


revision = "o4p5q6r7s8t9"
down_revision = "n3o4p5q6r7s8"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(
            sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.create_index("ix_products_is_published", ["is_published"])


def downgrade():
    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_index("ix_products_is_published")
        batch_op.drop_column("is_published")