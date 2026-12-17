"""remove product categories and category management

Revision ID: h8i9j0k1l2m3
Revises: g7c8d9e0f1a2
"""

from alembic import op
import sqlalchemy as sa


revision = "h8i9j0k1l2m3"
down_revision = "g7c8d9e0f1a2"
branch_labels = None
depends_on = None


CATEGORY_PERMISSION_CODES = (
    "categories.view",
    "categories.create",
    "categories.edit",
    "categories.disable",
)


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if inspector.has_table("products"):
        product_columns = {
            column["name"] for column in inspector.get_columns("products")
        }
        if "category_id" in product_columns:
            category_indexes = [
                index["name"]
                for index in inspector.get_indexes("products")
                if "category_id" in index.get("column_names", [])
            ]
            category_foreign_keys = [
                foreign_key["name"]
                for foreign_key in inspector.get_foreign_keys("products")
                if foreign_key.get("constrained_columns") == ["category_id"]
            ]
            with op.batch_alter_table("products") as batch_op:
                for index_name in category_indexes:
                    batch_op.drop_index(index_name)
                for constraint_name in category_foreign_keys:
                    if constraint_name:
                        batch_op.drop_constraint(
                            constraint_name, type_="foreignkey"
                        )
                batch_op.drop_column("category_id")

    inspector = sa.inspect(connection)
    if inspector.has_table("role_permissions") and inspector.has_table("permissions"):
        connection.execute(
            sa.text("""
                DELETE FROM role_permissions
                WHERE permission_id IN (
                    SELECT id FROM permissions WHERE code IN :codes
                )
            """).bindparams(sa.bindparam("codes", expanding=True)),
            {"codes": CATEGORY_PERMISSION_CODES},
        )
    if inspector.has_table("permissions"):
        connection.execute(
            sa.text("DELETE FROM permissions WHERE code IN :codes").bindparams(
                sa.bindparam("codes", expanding=True)
            ),
            {"codes": CATEGORY_PERMISSION_CODES},
        )
    if sa.inspect(connection).has_table("categories"):
        op.drop_table("categories")


def downgrade():
    raise RuntimeError(
        "Removing categories permanently removes category assignments. Restore a database backup to return to a previous revision."
    )
