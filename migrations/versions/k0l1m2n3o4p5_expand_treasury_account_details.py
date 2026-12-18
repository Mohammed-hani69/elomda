"""expand treasury account details

Revision ID: k0l1m2n3o4p5
Revises: j9k0l1m2n3o4
"""

from alembic import op
import sqlalchemy as sa


revision = "k0l1m2n3o4p5"
down_revision = "j9k0l1m2n3o4"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("cashboxes") as batch_op:
        batch_op.add_column(sa.Column("opening_balance_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("branch_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("custodian_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("account_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_cashboxes_branch_id_branches",
            "branches",
            ["branch_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_cashboxes_custodian_id_users",
            "users",
            ["custodian_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_cashboxes_account_id_accounts",
            "accounts",
            ["account_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("bank_accounts") as batch_op:
        batch_op.add_column(sa.Column("bank_branch", sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column("account_holder", sa.String(length=150), nullable=True))
        batch_op.add_column(sa.Column("iban", sa.String(length=34), nullable=True))
        batch_op.add_column(sa.Column("opening_balance_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("branch_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("account_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_bank_accounts_branch_id_branches",
            "branches",
            ["branch_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_bank_accounts_account_id_accounts",
            "accounts",
            ["account_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade():
    with op.batch_alter_table("bank_accounts") as batch_op:
        batch_op.drop_constraint("fk_bank_accounts_account_id_accounts", type_="foreignkey")
        batch_op.drop_constraint("fk_bank_accounts_branch_id_branches", type_="foreignkey")
        batch_op.drop_column("account_id")
        batch_op.drop_column("branch_id")
        batch_op.drop_column("opening_balance_date")
        batch_op.drop_column("iban")
        batch_op.drop_column("account_holder")
        batch_op.drop_column("bank_branch")

    with op.batch_alter_table("cashboxes") as batch_op:
        batch_op.drop_constraint("fk_cashboxes_account_id_accounts", type_="foreignkey")
        batch_op.drop_constraint("fk_cashboxes_custodian_id_users", type_="foreignkey")
        batch_op.drop_constraint("fk_cashboxes_branch_id_branches", type_="foreignkey")
        batch_op.drop_column("account_id")
        batch_op.drop_column("custodian_id")
        batch_op.drop_column("branch_id")
        batch_op.drop_column("opening_balance_date")
