from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, UniqueConstraint, text

from app.extensions import db


class Brand(db.Model):
    __tablename__ = "brands"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    products = db.relationship("Product", back_populates="brand")

    __table_args__ = (
        CheckConstraint("length(name) > 0", name="ck_brands_name_not_empty"),
        Index("ix_brands_is_active", "is_active"),
    )


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(200), nullable=False)
    brand_id = db.Column(db.Integer, db.ForeignKey("brands.id", ondelete="SET NULL"), nullable=True)
    base_unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    cost_price = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    sale_price = db.Column(db.Numeric(18, 4), nullable=False, default=0)
    minimum_stock = db.Column(db.Numeric(18, 6), nullable=False, default=0)
    image_filename = db.Column(db.String(255), nullable=True)
    description = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    is_published = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    brand = db.relationship("Brand", back_populates="products")
    base_unit = db.relationship("Unit", foreign_keys=[base_unit_id], back_populates="products")
    barcodes = db.relationship("ProductBarcode", back_populates="product", cascade="all, delete-orphan")
    product_units = db.relationship("ProductUnit", back_populates="product", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("length(code) > 0", name="ck_products_code_not_empty"),
        CheckConstraint("cost_price >= 0", name="ck_products_cost_price"),
        CheckConstraint("sale_price >= 0", name="ck_products_sale_price"),
        CheckConstraint("minimum_stock >= 0", name="ck_products_minimum_stock"),
        Index("ix_products_brand_id", "brand_id"),
        Index("ix_products_base_unit_id", "base_unit_id"),
        Index("ix_products_is_active", "is_active"),
    )


class ProductBarcode(db.Model):
    __tablename__ = "product_barcodes"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    barcode = db.Column(db.String(100), nullable=False, unique=True)
    is_primary = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    product = db.relationship("Product", back_populates="barcodes")
    unit = db.relationship("Unit")

    __table_args__ = (
        CheckConstraint("length(barcode) > 0", name="ck_product_barcodes_barcode_not_empty"),
        UniqueConstraint("product_id", "barcode", name="uq_product_barcodes_product_barcode"),
        Index("ix_product_barcodes_product_id", "product_id"),
        Index("ix_product_barcodes_unit_id", "unit_id"),
        Index("ix_product_barcodes_is_active", "is_active"),
        Index(
            "uq_product_barcodes_primary_per_product",
            "product_id",
            unique=True,
            sqlite_where=text("is_primary = 1"),
            postgresql_where=text("is_primary = true"),
        ),
    )


class ProductUnit(db.Model):
    __tablename__ = "product_units"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    unit_id = db.Column(db.Integer, db.ForeignKey("units.id", ondelete="RESTRICT"), nullable=False)
    conversion_factor = db.Column(db.Numeric(18, 6), nullable=False, default=1)
    is_base_unit = db.Column(db.Boolean, nullable=False, default=False)
    is_purchase_unit = db.Column(db.Boolean, nullable=False, default=False)
    is_sale_unit = db.Column(db.Boolean, nullable=False, default=False)

    product = db.relationship("Product", back_populates="product_units")
    unit = db.relationship("Unit", back_populates="product_units")

    __table_args__ = (
        CheckConstraint("conversion_factor > 0", name="ck_product_units_conversion_factor"),
        UniqueConstraint("product_id", "unit_id", name="uq_product_units_product_unit"),
        Index(
            "uq_product_units_base_per_product",
            "product_id",
            unique=True,
            sqlite_where=text("is_base_unit = 1"),
            postgresql_where=text("is_base_unit = true"),
        ),
        Index("ix_product_units_product_id", "product_id"),
        Index("ix_product_units_unit_id", "unit_id"),
    )
