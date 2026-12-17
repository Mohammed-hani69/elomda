from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index

from app.extensions import db


class Unit(db.Model):
    __tablename__ = "units"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), nullable=False, unique=True)
    name = db.Column(db.String(100), nullable=False)
    symbol = db.Column(db.String(20), nullable=True)
    decimal_places = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    products = db.relationship("Product", foreign_keys="Product.base_unit_id", back_populates="base_unit")
    product_units = db.relationship("ProductUnit", back_populates="unit")

    __table_args__ = (
        CheckConstraint("length(code) > 0", name="ck_units_code_not_empty"),
        CheckConstraint("length(name) > 0", name="ck_units_name_not_empty"),
        CheckConstraint("decimal_places >= 0 AND decimal_places <= 6", name="ck_units_decimal_places"),
        Index("ix_units_is_active", "is_active"),
    )
