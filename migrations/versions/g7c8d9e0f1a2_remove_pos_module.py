"""remove POS tables while preserving sales invoices as ordinary sales

Revision ID: g7c8d9e0f1a2
Revises: f6a7b8c9d0e1
"""

from alembic import op
import sqlalchemy as sa


revision = "g7c8d9e0f1a2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


POS_PERMISSION_CODES = ("pos.use", "pos.close", "pos.register.manage")


def _quoted(identifier):
    return op.get_bind().dialect.identifier_preparer.quote(identifier)


def _remove_demo_pos_warehouse(connection):
    demo_id = connection.execute(
        sa.text("SELECT id FROM warehouses WHERE code = 'DEMO-POS'")
    ).scalar_one_or_none()
    if demo_id is None:
        return

    main_id = connection.execute(
        sa.text("SELECT id FROM warehouses WHERE code = 'DEMO-MAIN'")
    ).scalar_one_or_none()
    if main_id is None:
        raise RuntimeError(
            "Cannot remove DEMO-POS warehouse without DEMO-MAIN to preserve its sales and stock."
        )

    other_transfers = connection.execute(
        sa.text("""
            SELECT reference
            FROM stock_transfers
            WHERE (from_warehouse_id = :demo_id OR to_warehouse_id = :demo_id)
              AND reference != 'DEMO-TRANSFER-001'
        """),
        {"demo_id": demo_id},
    ).scalars().all()
    if other_transfers:
        raise RuntimeError(
            "Cannot remove DEMO-POS warehouse because non-demo stock transfers still reference it: "
            + ", ".join(other_transfers)
        )

    transfer_id = connection.execute(
        sa.text("SELECT id FROM stock_transfers WHERE reference = 'DEMO-TRANSFER-001'")
    ).scalar_one_or_none()
    if transfer_id is not None:
        connection.execute(
            sa.text("DELETE FROM stock_movements WHERE source_type = 'stock_transfer' AND source_id = :transfer_id"),
            {"transfer_id": transfer_id},
        )
        connection.execute(
            sa.text("DELETE FROM stock_transfer_lines WHERE transfer_id = :transfer_id"),
            {"transfer_id": transfer_id},
        )
        connection.execute(
            sa.text("DELETE FROM stock_transfers WHERE id = :transfer_id"),
            {"transfer_id": transfer_id},
        )

    connection.execute(sa.text("""
        UPDATE stock_balances AS target
        SET available_quantity = target.available_quantity + (
                SELECT source.available_quantity
                FROM stock_balances AS source
                WHERE source.product_id = target.product_id AND source.warehouse_id = :demo_id
            ),
            reserved_quantity = target.reserved_quantity + (
                SELECT source.reserved_quantity
                FROM stock_balances AS source
                WHERE source.product_id = target.product_id AND source.warehouse_id = :demo_id
            )
        WHERE target.warehouse_id = :main_id
          AND EXISTS (
              SELECT 1 FROM stock_balances AS source
              WHERE source.product_id = target.product_id AND source.warehouse_id = :demo_id
          )
    """), {"demo_id": demo_id, "main_id": main_id})
    connection.execute(sa.text("""
        INSERT INTO stock_balances (
            product_id, warehouse_id, available_quantity, reserved_quantity, updated_at
        )
        SELECT source.product_id, :main_id, source.available_quantity, source.reserved_quantity, source.updated_at
        FROM stock_balances AS source
        WHERE source.warehouse_id = :demo_id
          AND NOT EXISTS (
              SELECT 1 FROM stock_balances AS target
              WHERE target.product_id = source.product_id AND target.warehouse_id = :main_id
          )
    """), {"demo_id": demo_id, "main_id": main_id})
    connection.execute(
        sa.text("DELETE FROM stock_balances WHERE warehouse_id = :demo_id"),
        {"demo_id": demo_id},
    )

    inspector = sa.inspect(connection)
    for table_name in inspector.get_table_names():
        if table_name in ("stock_balances", "stock_transfers"):
            continue
        for foreign_key in inspector.get_foreign_keys(table_name):
            if foreign_key.get("referred_table") != "warehouses":
                continue
            for column_name in foreign_key.get("constrained_columns") or ():
                if table_name == "pos_registers":
                    continue
                statement = (
                    f"UPDATE {_quoted(table_name)} "
                    f"SET {_quoted(column_name)} = :main_id "
                    f"WHERE {_quoted(column_name)} = :demo_id"
                )
                connection.execute(sa.text(statement), {"demo_id": demo_id, "main_id": main_id})

    inspector = sa.inspect(connection)
    for table_name in inspector.get_table_names():
        for foreign_key in inspector.get_foreign_keys(table_name):
            if foreign_key.get("referred_table") != "warehouses":
                continue
            for column_name in foreign_key.get("constrained_columns") or ():
                statement = (
                    f"SELECT COUNT(*) FROM {_quoted(table_name)} "
                    f"WHERE {_quoted(column_name)} = :demo_id"
                )
                count = connection.execute(sa.text(statement), {"demo_id": demo_id}).scalar_one()
                if count:
                    raise RuntimeError(
                        f"Cannot remove DEMO-POS warehouse: {table_name}.{column_name} still has {count} references."
                    )

    connection.execute(
        sa.text("DELETE FROM warehouses WHERE id = :demo_id"),
        {"demo_id": demo_id},
    )


def upgrade():
    connection = op.get_bind()

    connection.execute(sa.text("DELETE FROM pos_transaction_items"))
    connection.execute(sa.text("DELETE FROM pos_transactions"))
    connection.execute(sa.text("DELETE FROM pos_sessions"))
    connection.execute(sa.text("DELETE FROM pos_registers"))

    connection.execute(sa.text("""
        DELETE FROM role_permissions
        WHERE permission_id IN (
            SELECT id FROM permissions WHERE code IN :codes
        )
    """).bindparams(sa.bindparam("codes", expanding=True)), {"codes": POS_PERMISSION_CODES})
    connection.execute(sa.text("""
        DELETE FROM permissions WHERE code IN :codes
    """).bindparams(sa.bindparam("codes", expanding=True)), {"codes": POS_PERMISSION_CODES})

    _remove_demo_pos_warehouse(connection)

    op.drop_table("pos_transaction_items")
    op.drop_table("pos_transactions")
    op.drop_table("pos_sessions")
    op.drop_table("pos_registers")


def downgrade():
    raise RuntimeError(
        "Removing POS data is irreversible. Restore a database backup to return to a previous revision."
    )
