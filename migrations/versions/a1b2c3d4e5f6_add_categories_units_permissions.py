"""add categories and units permissions

Revision ID: a1b2c3d4e5f6
Revises: 90c036b68e14
Create Date: 2026-12-16

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f6"
down_revision = "90c036b68e14"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.create_check_constraint("ck_categories_name_not_empty", "length(name) > 0")

    with op.batch_alter_table("units", schema=None) as batch_op:
        batch_op.create_check_constraint("ck_units_name_not_empty", "length(name) > 0")

    permissions_table = sa.table(
        "permissions",
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("module", sa.String()),
        sa.column("is_active", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(permissions_table, [
        {"code": code, "name": name, "module": module, "is_active": True, "created_at": now, "updated_at": now}
        for code, name, module in (
            ("categories.view", "عرض التصنيفات", "categories"),
            ("categories.create", "إضافة تصنيف", "categories"),
            ("categories.edit", "تعديل تصنيف", "categories"),
            ("categories.disable", "تعطيل تصنيف", "categories"),
            ("units.view", "عرض وحدات القياس", "units"),
            ("units.create", "إضافة وحدة قياس", "units"),
            ("units.edit", "تعديل وحدة قياس", "units"),
        )
    ])


def downgrade():
    permissions_table = sa.table("permissions", sa.column("code", sa.String()))
    op.execute(permissions_table.delete().where(permissions_table.c.code.in_(
        "categories.view", "categories.create", "categories.edit", "categories.disable",
        "units.view", "units.create", "units.edit",
    )))

    with op.batch_alter_table("units", schema=None) as batch_op:
        batch_op.drop_constraint("ck_units_name_not_empty", type_="check")

    with op.batch_alter_table("categories", schema=None) as batch_op:
        batch_op.drop_constraint("ck_categories_name_not_empty", type_="check")
