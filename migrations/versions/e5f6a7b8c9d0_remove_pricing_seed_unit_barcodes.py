"""remove sales price lists and seed the hidden default unit/barcodes

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-17 12:30:00.000000

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def _ean13(seed):
    base = f"200{seed:09d}"[:12].zfill(12)
    total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(base))
    return base + str((10 - (total % 10)) % 10)


def upgrade():
    bind = op.get_bind()

    op.drop_index('ix_sales_price_items_customer', table_name='sales_price_list_items', if_exists=True)
    op.drop_index('ix_sales_price_items_product', table_name='sales_price_list_items', if_exists=True)
    op.drop_table('sales_price_list_items', if_exists=True)
    op.drop_index('ix_sales_price_lists_active', table_name='sales_price_lists', if_exists=True)
    op.drop_index('ix_sales_price_lists_type', table_name='sales_price_lists', if_exists=True)
    op.drop_table('sales_price_lists', if_exists=True)

    units = sa.table('units', sa.column('id', sa.Integer()), sa.column('code', sa.String()), sa.column('name', sa.String()), sa.column('symbol', sa.String()), sa.column('decimal_places', sa.Integer()), sa.column('is_active', sa.Boolean()), sa.column('created_at', sa.DateTime(timezone=True)), sa.column('updated_at', sa.DateTime(timezone=True)))
    unit = bind.execute(sa.select(units.c.id).where(units.c.code == 'PCS')).first()
    if unit is None:
        now = datetime.now(timezone.utc)
        bind.execute(units.insert().values(code='PCS', name='قطعة', symbol='قطعة', decimal_places=3, is_active=True, created_at=now, updated_at=now))
        unit = bind.execute(sa.select(units.c.id).where(units.c.code == 'PCS')).first()
    unit_id = unit.id

    products = sa.table('products', sa.column('id', sa.Integer()), sa.column('base_unit_id', sa.Integer()), sa.column('image_filename', sa.String()))
    product_units = sa.table('product_units', sa.column('product_id', sa.Integer()), sa.column('unit_id', sa.Integer()), sa.column('conversion_factor', sa.Numeric()), sa.column('is_base_unit', sa.Boolean()), sa.column('is_purchase_unit', sa.Boolean()), sa.column('is_sale_unit', sa.Boolean()))
    barcodes = sa.table('product_barcodes', sa.column('product_id', sa.Integer()), sa.column('unit_id', sa.Integer()), sa.column('barcode', sa.String()), sa.column('is_primary', sa.Boolean()), sa.column('is_active', sa.Boolean()), sa.column('created_at', sa.DateTime(timezone=True)))

    for row in bind.execute(sa.select(products.c.id, products.c.base_unit_id).order_by(products.c.id)).all():
        bind.execute(products.update().where(products.c.id == row.id).values(base_unit_id=unit_id, image_filename=None))
        exists = bind.execute(sa.select(product_units.c.product_id).where(product_units.c.product_id == row.id, product_units.c.unit_id == unit_id)).first()
        if exists is None:
            bind.execute(product_units.insert().values(product_id=row.id, unit_id=unit_id, conversion_factor='1', is_base_unit=True, is_purchase_unit=True, is_sale_unit=True))

        barcode_exists = bind.execute(sa.select(barcodes.c.barcode).where(barcodes.c.product_id == row.id, barcodes.c.is_primary == True)).first()
        if barcode_exists is None:
            barcode = _ean13(row.id)
            while bind.execute(sa.select(barcodes.c.barcode).where(barcodes.c.barcode == barcode)).first():
                barcode = _ean13(row.id + 1000000)
            bind.execute(barcodes.insert().values(product_id=row.id, unit_id=unit_id, barcode=barcode, is_primary=True, is_active=True, created_at=datetime.now(timezone.utc)))


def downgrade():
    pass
