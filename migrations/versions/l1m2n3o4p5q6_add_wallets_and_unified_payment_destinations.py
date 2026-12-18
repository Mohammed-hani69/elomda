"""add wallets and unified payment destinations

Revision ID: l1m2n3o4p5q6
Revises: k0l1m2n3o4p5
"""

from alembic import op
import sqlalchemy as sa


revision = "l1m2n3o4p5q6"
down_revision = "k0l1m2n3o4p5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wallet_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=True),
        sa.Column("wallet_number", sa.String(length=100), nullable=True),
        sa.Column("account_holder", sa.String(length=150), nullable=True),
        sa.Column("opening_balance", sa.Numeric(18, 4), nullable=False),
        sa.Column("opening_balance_date", sa.Date(), nullable=True),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("opening_balance >= 0", name="ck_wallet_accounts_opening_balance"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    with op.batch_alter_table("treasury_vouchers") as batch_op:
        batch_op.drop_constraint("ck_treasury_voucher_destination", type_="check")
        batch_op.add_column(sa.Column("wallet_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("counter_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payment_method", sa.String(length=30), nullable=True))
        batch_op.create_foreign_key(
            "fk_treasury_vouchers_wallet_account_id_wallet_accounts",
            "wallet_accounts",
            ["wallet_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_treasury_vouchers_counter_account_id_accounts",
            "accounts",
            ["counter_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_treasury_voucher_destination",
            "(cashbox_id is not null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is not null)",
        )

    with op.batch_alter_table("treasury_transfers") as batch_op:
        batch_op.drop_constraint("ck_treasury_transfers_type", type_="check")
        batch_op.create_check_constraint(
            "ck_treasury_transfers_type",
            "from_type in ('cashbox','bank','wallet') and to_type in ('cashbox','bank','wallet')",
        )

    with op.batch_alter_table("expense_payments") as batch_op:
        batch_op.drop_constraint("ck_expense_payments_destination", type_="check")
        batch_op.add_column(sa.Column("wallet_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("payment_method", sa.String(length=30), nullable=False, server_default="cash")
        )
        batch_op.add_column(sa.Column("treasury_voucher_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_expense_payments_wallet_account_id_wallet_accounts",
            "wallet_accounts",
            ["wallet_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_expense_payments_treasury_voucher_id_treasury_vouchers",
            "treasury_vouchers",
            ["treasury_voucher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_expense_payments_treasury_voucher_id", ["treasury_voucher_id"]
        )
        batch_op.create_check_constraint(
            "ck_expense_payments_destination",
            "(cashbox_id is not null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is not null)",
        )

    with op.batch_alter_table("supplier_payments") as batch_op:
        batch_op.add_column(sa.Column("cashbox_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("bank_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("wallet_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("treasury_voucher_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_supplier_payments_cashbox_id_cashboxes",
            "cashboxes",
            ["cashbox_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_supplier_payments_treasury_voucher_id_treasury_vouchers",
            "treasury_vouchers",
            ["treasury_voucher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_supplier_payments_treasury_voucher_id", ["treasury_voucher_id"]
        )
        batch_op.create_foreign_key(
            "fk_supplier_payments_bank_account_id_bank_accounts",
            "bank_accounts",
            ["bank_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_supplier_payments_wallet_account_id_wallet_accounts",
            "wallet_accounts",
            ["wallet_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_supplier_payments_destination",
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is not null and bank_account_id is null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null and wallet_account_id is null) or "
            "(cashbox_id is null and bank_account_id is null and wallet_account_id is not null)",
        )

    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.add_column(sa.Column("cashbox_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("bank_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("wallet_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payment_method", sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column("treasury_voucher_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_sales_invoices_cashbox_id_cashboxes",
            "cashboxes",
            ["cashbox_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_sales_invoices_bank_account_id_bank_accounts",
            "bank_accounts",
            ["bank_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_sales_invoices_wallet_account_id_wallet_accounts",
            "wallet_accounts",
            ["wallet_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_sales_invoices_treasury_voucher_id_treasury_vouchers",
            "treasury_vouchers",
            ["treasury_voucher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_sales_invoices_treasury_voucher_id", ["treasury_voucher_id"]
        )

    with op.batch_alter_table("purchase_invoices") as batch_op:
        batch_op.add_column(sa.Column("cashbox_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("bank_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("wallet_account_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payment_method", sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column("treasury_voucher_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_purchase_invoices_cashbox_id_cashboxes",
            "cashboxes",
            ["cashbox_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_purchase_invoices_bank_account_id_bank_accounts",
            "bank_accounts",
            ["bank_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_purchase_invoices_wallet_account_id_wallet_accounts",
            "wallet_accounts",
            ["wallet_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key(
            "fk_purchase_invoices_treasury_voucher_id_treasury_vouchers",
            "treasury_vouchers",
            ["treasury_voucher_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_purchase_invoices_treasury_voucher_id", ["treasury_voucher_id"]
        )

def downgrade():
    with op.batch_alter_table("purchase_invoices") as batch_op:
        batch_op.drop_constraint("uq_purchase_invoices_treasury_voucher_id", type_="unique")
        batch_op.drop_constraint(
            "fk_purchase_invoices_treasury_voucher_id_treasury_vouchers", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_purchase_invoices_wallet_account_id_wallet_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_purchase_invoices_bank_account_id_bank_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint("fk_purchase_invoices_cashbox_id_cashboxes", type_="foreignkey")
        batch_op.drop_column("treasury_voucher_id")
        batch_op.drop_column("payment_method")
        batch_op.drop_column("wallet_account_id")
        batch_op.drop_column("bank_account_id")
        batch_op.drop_column("cashbox_id")

    with op.batch_alter_table("sales_invoices") as batch_op:
        batch_op.drop_constraint("uq_sales_invoices_treasury_voucher_id", type_="unique")
        batch_op.drop_constraint("fk_sales_invoices_treasury_voucher_id_treasury_vouchers", type_="foreignkey")
        batch_op.drop_constraint("fk_sales_invoices_wallet_account_id_wallet_accounts", type_="foreignkey")
        batch_op.drop_constraint("fk_sales_invoices_bank_account_id_bank_accounts", type_="foreignkey")
        batch_op.drop_constraint("fk_sales_invoices_cashbox_id_cashboxes", type_="foreignkey")
        batch_op.drop_column("treasury_voucher_id")
        batch_op.drop_column("payment_method")
        batch_op.drop_column("wallet_account_id")
        batch_op.drop_column("bank_account_id")
        batch_op.drop_column("cashbox_id")

    with op.batch_alter_table("supplier_payments") as batch_op:
        batch_op.drop_constraint("ck_supplier_payments_destination", type_="check")
        batch_op.drop_constraint("uq_supplier_payments_treasury_voucher_id", type_="unique")
        batch_op.drop_constraint(
            "fk_supplier_payments_treasury_voucher_id_treasury_vouchers", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_supplier_payments_wallet_account_id_wallet_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_supplier_payments_bank_account_id_bank_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint("fk_supplier_payments_cashbox_id_cashboxes", type_="foreignkey")
        batch_op.drop_column("wallet_account_id")
        batch_op.drop_column("treasury_voucher_id")
        batch_op.drop_column("bank_account_id")
        batch_op.drop_column("cashbox_id")

    with op.batch_alter_table("expense_payments") as batch_op:
        batch_op.drop_constraint("ck_expense_payments_destination", type_="check")
        batch_op.drop_constraint("uq_expense_payments_treasury_voucher_id", type_="unique")
        batch_op.drop_constraint(
            "fk_expense_payments_wallet_account_id_wallet_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_expense_payments_treasury_voucher_id_treasury_vouchers", type_="foreignkey"
        )
        batch_op.drop_column("payment_method")
        batch_op.drop_column("wallet_account_id")
        batch_op.drop_column("treasury_voucher_id")
        batch_op.create_check_constraint(
            "ck_expense_payments_destination",
            "(cashbox_id is not null and bank_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null)",
        )

    with op.batch_alter_table("treasury_transfers") as batch_op:
        batch_op.drop_constraint("ck_treasury_transfers_type", type_="check")
        batch_op.create_check_constraint(
            "ck_treasury_transfers_type",
            "from_type in ('cashbox','bank') and to_type in ('cashbox','bank')",
        )

    with op.batch_alter_table("treasury_vouchers") as batch_op:
        batch_op.drop_constraint("ck_treasury_voucher_destination", type_="check")
        batch_op.drop_constraint(
            "fk_treasury_vouchers_wallet_account_id_wallet_accounts", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "fk_treasury_vouchers_counter_account_id_accounts", type_="foreignkey"
        )
        batch_op.drop_column("payment_method")
        batch_op.drop_column("counter_account_id")
        batch_op.drop_column("wallet_account_id")
        batch_op.create_check_constraint(
            "ck_treasury_voucher_destination",
            "(cashbox_id is not null and bank_account_id is null) or "
            "(cashbox_id is null and bank_account_id is not null)",
        )

    op.drop_table("wallet_accounts")
