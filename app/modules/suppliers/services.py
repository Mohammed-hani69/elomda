from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.suppliers.models import Supplier, SupplierTransaction


class SupplierService:
    @staticmethod
    def _decimal(value, field_name, allow_negative=False):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"قيمة {field_name} غير صحيحة")
        if not allow_negative and amount < 0:
            raise ValueError(f"قيمة {field_name} لا يمكن أن تكون سالبة")
        return amount

    @staticmethod
    def create_supplier(data, created_by_id):
        code = data.get("code", "").strip()
        name = " ".join(data.get("name", "").split())
        if not code or not name:
            raise ValueError("رمز المورد واسم المورد مطلوبان")

        supplier = Supplier(
            code=code,
            name=name,
            contact_person=data.get("contact_person", "").strip() or None,
            phone=data.get("phone", "").strip() or None,
            mobile=data.get("mobile", "").strip() or None,
            email=data.get("email", "").strip() or None,
            tax_number=data.get("tax_number", "").strip() or None,
            address=data.get("address", "").strip() or None,
            payment_terms=data.get("payment_terms", "").strip() or None,
            credit_limit=SupplierService._decimal(data.get("credit_limit"), "حد الائتمان"),
            opening_balance=SupplierService._decimal(data.get("opening_balance"), "الرصيد الافتتاحي", allow_negative=True),
        )

        db.session.add(supplier)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("رمز المورد أو الرقم الضريبي مستخدم بالفعل")

        SupplierService._record_opening_balance(supplier, created_by_id)

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر حفظ بيانات المورد")
        return supplier

    @staticmethod
    def update_supplier(supplier, data, created_by_id):
        code = data.get("code", "").strip()
        name = " ".join(data.get("name", "").split())
        if not code or not name:
            raise ValueError("رمز المورد واسم المورد مطلوبان")

        duplicate_code = Supplier.query.filter(Supplier.code == code, Supplier.id != supplier.id).first()
        if duplicate_code:
            raise ValueError("رمز المورد مستخدم بالفعل")

        tax_number = data.get("tax_number", "").strip() or None
        duplicate_tax = Supplier.query.filter(Supplier.tax_number == tax_number, Supplier.id != supplier.id).first() if tax_number else None
        if duplicate_tax:
            raise ValueError("الرقم الضريبي مستخدم بالفعل")

        old_opening_balance = supplier.opening_balance
        new_opening_balance = SupplierService._decimal(data.get("opening_balance"), "الرصيد الافتتاحي", allow_negative=True)

        supplier.code = code
        supplier.name = name
        supplier.contact_person = data.get("contact_person", "").strip() or None
        supplier.phone = data.get("phone", "").strip() or None
        supplier.mobile = data.get("mobile", "").strip() or None
        supplier.email = data.get("email", "").strip() or None
        supplier.tax_number = tax_number
        supplier.address = data.get("address", "").strip() or None
        supplier.payment_terms = data.get("payment_terms", "").strip() or None
        supplier.credit_limit = SupplierService._decimal(data.get("credit_limit"), "حد الائتمان")
        supplier.opening_balance = new_opening_balance
        supplier.is_active = data.get("is_active") == "on"

        if old_opening_balance != new_opening_balance:
            difference = new_opening_balance - old_opening_balance
            if difference > 0:
                debit_amount = Decimal("0")
                credit_amount = difference
            else:
                debit_amount = abs(difference)
                credit_amount = Decimal("0")

            db.session.add(SupplierTransaction(
                supplier_id=supplier.id,
                reference=f"OPEN-{supplier.code}",
                transaction_type="opening_adjustment",
                source_type="supplier_opening_adjustment",
                source_id=None,
                debit_amount=debit_amount,
                credit_amount=credit_amount,
                description="تعديل الرصيد الافتتاحي",
                created_by_id=created_by_id,
            ))

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر حفظ بيانات المورد")
        return supplier

    @staticmethod
    def set_active(supplier, is_active):
        supplier.is_active = is_active
        db.session.commit()
        return supplier

    @staticmethod
    def _record_opening_balance(supplier, created_by_id):
        if supplier.opening_balance == 0:
            return

        if supplier.opening_balance > 0:
            debit_amount = Decimal("0")
            credit_amount = supplier.opening_balance
        else:
            debit_amount = abs(supplier.opening_balance)
            credit_amount = Decimal("0")

        db.session.add(SupplierTransaction(
            supplier=supplier,
            reference=f"OPEN-{supplier.code}",
            transaction_type="opening_balance",
            source_type="supplier_opening",
            source_id=supplier.id,
            debit_amount=debit_amount,
            credit_amount=credit_amount,
            description="الرصيد الافتتاحي للمورد",
            created_by_id=created_by_id,
        ))

    @staticmethod
    def account_balance(supplier):
        debit = sum((transaction.debit_amount for transaction in supplier.transactions), Decimal("0"))
        credit = sum((transaction.credit_amount for transaction in supplier.transactions), Decimal("0"))
        return credit - debit
