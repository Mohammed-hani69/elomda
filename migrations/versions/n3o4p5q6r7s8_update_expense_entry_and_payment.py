"""update expense entry and payment flow

Revision ID: n3o4p5q6r7s8
Revises: m2n3o4p5q6r7
"""

from alembic import op
import sqlalchemy as sa


revision = "n3o4p5q6r7s8"
down_revision = "m2n3o4p5q6r7"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("expenses") as batch_op:
        batch_op.alter_column(
            "category_id",
            existing_type=sa.Integer(),
            nullable=True,
        )
        batch_op.add_column(sa.Column("expense_account_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_expenses_expense_account_id_accounts",
            "accounts",
            ["expense_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade():
    with op.batch_alter_table("expenses") as batch_op:
        batch_op.drop_constraint(
            "fk_expenses_expense_account_id_accounts",
            type_="foreignkey",
        )
        batch_op.drop_column("expense_account_id")
        batch_op.alter_column(
            "category_id",
            existing_type=sa.Integer(),
            nullable=False,
        )
