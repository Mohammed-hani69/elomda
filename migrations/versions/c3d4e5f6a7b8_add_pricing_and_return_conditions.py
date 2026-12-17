"""add pricing lists and return stock conditions

Revision ID: c3d4e5f6a7b8
Revises: 47468739a9e1
Create Date: 2026-12-17 09:30:00.000000

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = 'c3d4e5f6a7b8'
down_revision = '47468739a9e1'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'sales_price_lists',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('price_type', sa.String(length=30), nullable=False),
        sa.Column('allow_discount', sa.Boolean(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('valid_from', sa.DateTime(timezone=True), nullable=True),
        sa.Column('valid_to', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("price_type in ('retail','wholesale','hotel','customer','other')", name='ck_sales_price_lists_type'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('ix_sales_price_lists_type', 'sales_price_lists', ['price_type'], unique=False)
    op.create_index('ix_sales_price_lists_active', 'sales_price_lists', ['is_active'], unique=False)

    op.create_table(
        'sales_price_list_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('price_list_id', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('unit_id', sa.Integer(), nullable=False),
        sa.Column('customer_id', sa.Integer(), nullable=True),
        sa.Column('customer_type', sa.String(length=30), nullable=True),
        sa.Column('price_group', sa.String(length=100), nullable=True),
        sa.Column('min_quantity', sa.Numeric(18, 6), nullable=False),
        sa.Column('max_quantity', sa.Numeric(18, 6), nullable=True),
        sa.Column('unit_price', sa.Numeric(18, 4), nullable=False),
        sa.Column('valid_from', sa.DateTime(timezone=True), nullable=True),
        sa.Column('valid_to', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.CheckConstraint('min_quantity > 0', name='ck_sales_price_item_min_qty'),
        sa.CheckConstraint('max_quantity is null or max_quantity >= min_quantity', name='ck_sales_price_item_qty_range'),
        sa.CheckConstraint('unit_price >= 0', name='ck_sales_price_item_price'),
        sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['price_list_id'], ['sales_price_lists.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['unit_id'], ['units.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_sales_price_items_product', 'sales_price_list_items', ['product_id'], unique=False)
    op.create_index('ix_sales_price_items_customer', 'sales_price_list_items', ['customer_id'], unique=False)

    op.add_column('sales_return_lines', sa.Column('stock_condition', sa.String(length=20), nullable=False, server_default='good'))
    op.add_column('purchase_return_lines', sa.Column('stock_condition', sa.String(length=20), nullable=False, server_default='good'))


def downgrade():
    op.drop_column('purchase_return_lines', 'stock_condition')
    op.drop_column('sales_return_lines', 'stock_condition')
    op.drop_index('ix_sales_price_items_customer', table_name='sales_price_list_items')
    op.drop_index('ix_sales_price_items_product', table_name='sales_price_list_items')
    op.drop_table('sales_price_list_items')
    op.drop_index('ix_sales_price_lists_active', table_name='sales_price_lists')
    op.drop_index('ix_sales_price_lists_type', table_name='sales_price_lists')
    op.drop_table('sales_price_lists')
