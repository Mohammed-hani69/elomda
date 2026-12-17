"""remove unused reserved inventory quantity

Revision ID: i8j9k0l1m2n3
Revises: h8i9j0k1l2m3
"""

from alembic import op
import sqlalchemy as sa


revision = "i8j9k0l1m2n3"
down_revision = "h8i9j0k1l2m3"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if not inspector.has_table("stock_balances"):
        return

    columns = {column["name"] for column in inspector.get_columns("stock_balances")}
    if "reserved_quantity" not in columns:
        return

    check_constraints = {
        constraint.get("name")
        for constraint in inspector.get_check_constraints("stock_balances")
    }
    with op.batch_alter_table("stock_balances") as batch_op:
        if "ck_stock_balances_reserved" in check_constraints:
            batch_op.drop_constraint("ck_stock_balances_reserved", type_="check")
        batch_op.drop_column("reserved_quantity")


def downgrade():
    with op.batch_alter_table("stock_balances") as batch_op:
        batch_op.add_column(
            sa.Column("reserved_quantity", sa.Numeric(precision=18, scale=6), nullable=False, server_default="0")
        )
        batch_op.create_check_constraint(
            "ck_stock_balances_reserved",
            "reserved_quantity >= 0",
        )
