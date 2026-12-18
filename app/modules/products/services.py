from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.products.models import Product


class ProductService:
    @staticmethod
    def _decimal(value, field_name):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"قيمة غير صحيحة في {field_name}")
        if amount < 0:
            raise ValueError(f"قيمة {field_name} لا يمكن أن تكون سالبة")
        return amount

    @staticmethod
    def update_product(product, data):
        name = " ".join(data.get("name", "").split())
        if not name:
            raise ValueError("اسم المنتج مطلوب")

        product.name = name
        product.cost_price = ProductService._decimal(data.get("cost_price"), "سعر الشراء")
        product.sale_price = ProductService._decimal(data.get("sale_price"), "سعر البيع")
        product.minimum_stock = ProductService._decimal(data.get("minimum_stock"), "الحد الأدنى للمخزون")
        product.is_active = data.get("is_active") == "on"

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر حفظ بيانات المنتج")
        return product

    @staticmethod
    def set_active(product, is_active):
        product.is_active = is_active
        db.session.commit()
        return product
