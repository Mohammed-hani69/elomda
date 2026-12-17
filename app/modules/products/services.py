from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.products.barcode_service import generate_ean13
from app.modules.products.models import Brand, Product, ProductBarcode, ProductUnit
from app.modules.units.models import Unit


class ProductService:
    @staticmethod
    def _decimal(value, field_name, allow_zero=True):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"قيمة غير صحيحة في {field_name}")
        if amount < 0:
            raise ValueError(f"قيمة {field_name} لا يمكن أن تكون سالبة")
        return amount

    @staticmethod
    def _brand(brand_id, brand_name):
        if brand_id:
            return db.session.get(Brand, brand_id)
        name = " ".join((brand_name or "").split())
        if not name:
            return None
        brand = Brand.query.filter(db.func.lower(Brand.name) == name.lower()).first()
        if brand:
            return brand
        brand = Brand(name=name)
        db.session.add(brand)
        db.session.flush()
        return brand

    @staticmethod
    def _ensure_default_unit():
        unit = Unit.query.filter_by(code="PCS").first()
        if unit is None:
            unit = Unit(code="PCS", name="قطعة", symbol="قطعة", decimal_places=3, is_active=True)
            db.session.add(unit)
            db.session.flush()
        return unit

    @staticmethod
    def _save_units(product, base_unit_id, unit_ids=None, purchase_unit_ids=None, sale_unit_ids=None, data=None):
        base_unit_id = int(base_unit_id)
        product.product_units.clear()

        unit_entries = {base_unit_id: (Decimal("1"), True, True, True)}
        for index, raw_unit_id in enumerate(unit_ids or []):
            if not raw_unit_id:
                continue
            unit_id = int(raw_unit_id)
            if unit_id == base_unit_id:
                continue
            try:
                factor = Decimal(str(data.get(f"conversion_{unit_id}") or "1"))
            except (InvalidOperation, ValueError, IndexError):
                raise ValueError("معامل التحويل غير صحيح")
            if factor <= 0:
                raise ValueError("معامل التحويل يجب أن يكون أكبر من صفر")
            unit_entries[unit_id] = (
                factor,
                False,
                unit_id in purchase_unit_ids,
                unit_id in sale_unit_ids,
            )

        if base_unit_id not in unit_entries:
            unit_entries[base_unit_id] = (Decimal("1"), True, True, True)

        for unit_id, (factor, is_base, is_purchase, is_sale) in unit_entries.items():
            product.product_units.append(ProductUnit(
                unit_id=unit_id,
                conversion_factor=factor,
                is_base_unit=is_base,
                is_purchase_unit=is_purchase,
                is_sale_unit=is_sale,
            ))

    @staticmethod
    def _save_barcodes(product, external_barcodes, base_unit_id):
        existing_primary = next((barcode for barcode in product.barcodes if barcode.is_primary), None)
        if existing_primary:
            return
        product.barcodes.clear()
        entries = []
        for line in (external_barcodes or "").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("|")
            barcode = parts[0].strip()
            unit_id = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip().isdigit() else int(base_unit_id)
            if not barcode:
                continue
            entries.append((barcode, unit_id))

        if not entries:
            entries.append((generate_ean13(), int(base_unit_id)))

        for index, (barcode, unit_id) in enumerate(entries):
            if ProductBarcode.query.filter_by(barcode=barcode).filter(ProductBarcode.product_id != product.id).first():
                raise ValueError("يوجد باركود مستخدم لمنتج آخر")
            product.barcodes.append(ProductBarcode(
                barcode=barcode,
                unit_id=unit_id,
                is_primary=index == 0,
                is_active=True,
            ))

    @staticmethod
    def update_product(product, data):
        code = data.get("code", "").strip()
        name = " ".join(data.get("name", "").split())
        if not code or not name:
            raise ValueError("رمز SKU واسم المنتج مطلوبان")

        existing_code = Product.query.filter(Product.code == code, Product.id != product.id).first()
        if existing_code:
            raise ValueError("رمز SKU مستخدم بالفعل")

        default_unit = ProductService._ensure_default_unit()
        base_unit_id = default_unit.id

        brand = ProductService._brand(data.get("brand_id"), data.get("brand_name"))
        product.code = code
        product.name = name
        product.brand = brand
        product.base_unit_id = base_unit_id
        product.cost_price = ProductService._decimal(data.get("cost_price"), "سعر الشراء")
        product.sale_price = ProductService._decimal(data.get("sale_price"), "سعر البيع")
        product.minimum_stock = ProductService._decimal(data.get("minimum_stock"), "الحد الأدنى للمخزون")
        product.description = data.get("description", "").strip() or None

        ProductService._save_units(product, base_unit_id)

        ProductService._save_barcodes(product, "", base_unit_id)

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("رمز SKU أو باركود مستخدم بالفعل")
        return product

    @staticmethod
    def set_active(product, is_active):
        product.is_active = is_active
        db.session.commit()
        return product
