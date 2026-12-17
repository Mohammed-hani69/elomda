from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.customers.models import Customer, CustomerCategory, CustomerTransaction


class CustomerService:
    @staticmethod
    def decimal(value, field_name, allow_negative=False):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(f"قيمة {field_name} غير صحيحة")
        if not allow_negative and amount < 0:
            raise ValueError(f"قيمة {field_name} لا يمكن أن تكون سالبة")
        return amount

    @staticmethod
    def ensure_category(category_name):
        name = " ".join((category_name or "").split())
        if not name:
            return None
        category = CustomerCategory.query.filter(db.func.lower(CustomerCategory.name) == name.lower()).first()
        if category:
            return category
        category = CustomerCategory(name=name)
        db.session.add(category)
        db.session.flush()
        return category

    @staticmethod
    def create_customer(data, created_by_id):
        code = data.get("code", "").strip()
        name = " ".join(data.get("name", "").split())
        customer_type = data.get("customer_type", "individual")
        if not code or not name:
            raise ValueError("رمز العميل واسم العميل مطلوبان")

        category = CustomerService.ensure_category(data.get("category_name", ""))
        if data.get("category_id"):
            category = db.session.get(CustomerCategory, int(data.get("category_id") or 0))

        customer = Customer(
            code=code,
            name=name,
            customer_type=customer_type,
            company_name=data.get("company_name", "").strip() or None,
            contact_person=data.get("contact_person", "").strip() or None,
            phone=data.get("phone", "").strip() or None,
            mobile=data.get("mobile", "").strip() or None,
            email=data.get("email", "").strip() or None,
            address=data.get("address", "").strip() or None,
            tax_number=data.get("tax_number", "").strip() or None,
            price_group=data.get("price_group", "").strip() or None,
            credit_limit=CustomerService.decimal(data.get("credit_limit"), "حد الائتمان"),
            payment_terms=data.get("payment_terms", "").strip() or None,
            payment_days=int(data.get("payment_days") or 0),
            opening_balance=CustomerService.decimal(data.get("opening_balance"), "الرصيد الافتتاحي", allow_negative=True),
            category=category,
        )

        if customer.payment_days < 0:
            raise ValueError("فترة السداد لا يمكن أن تكون سالبة")

        db.session.add(customer)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("رمز العميل أو الرقم الضريبي مستخدم بالفعل")

        CustomerService.record_opening_balance(customer, created_by_id)

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر حفظ بيانات العميل")
        return customer

    @staticmethod
    def update_customer(customer, data, created_by_id):
        code = data.get("code", "").strip()
        name = " ".join(data.get("name", "").split())
        if not code or not name:
            raise ValueError("رمز العميل واسم العميل مطلوبان")

        duplicate_code = Customer.query.filter(Customer.code == code, Customer.id != customer.id).first()
        if duplicate_code:
            raise ValueError("رمز العميل مستخدم بالفعل")

        tax_number = data.get("tax_number", "").strip() or None
        duplicate_tax = Customer.query.filter(Customer.tax_number == tax_number, Customer.id != customer.id).first() if tax_number else None
        if duplicate_tax:
            raise ValueError("الرقم الضريبي مستخدم بالفعل")

        category = CustomerService.ensure_category(data.get("category_name", ""))
        if data.get("category_id"):
            category = db.session.get(CustomerCategory, int(data.get("category_id") or 0))

        old_opening = customer.opening_balance
        new_opening = CustomerService.decimal(data.get("opening_balance"), "الرصيد الافتتاحي", allow_negative=True)
        payment_days = int(data.get("payment_days") or 0)
        if payment_days < 0:
            raise ValueError("فترة السداد لا يمكن أن تكون سالبة")

        customer.code = code
        customer.name = name
        customer.customer_type = data.get("customer_type", "individual")
        customer.company_name = data.get("company_name", "").strip() or None
        customer.contact_person = data.get("contact_person", "").strip() or None
        customer.phone = data.get("phone", "").strip() or None
        customer.mobile = data.get("mobile", "").strip() or None
        customer.email = data.get("email", "").strip() or None
        customer.address = data.get("address", "").strip() or None
        customer.tax_number = tax_number
        customer.price_group = data.get("price_group", "").strip() or None
        customer.credit_limit = CustomerService.decimal(data.get("credit_limit"), "حد الائتمان")
        customer.payment_terms = data.get("payment_terms", "").strip() or None
        customer.payment_days = payment_days
        customer.opening_balance = new_opening
        customer.category = category
        customer.is_active = data.get("is_active") == "on"

        if old_opening != new_opening:
            difference = new_opening - old_opening
            db.session.add(CustomerTransaction(
                customer_id=customer.id,
                reference=f"OPEN-{customer.code}",
                transaction_type="opening_adjustment",
                source_type="customer_opening_adjustment",
                source_id=None,
                debit_amount=difference if difference > 0 else Decimal("0"),
                credit_amount=abs(difference) if difference < 0 else Decimal("0"),
                description="تعديل الرصيد الافتتاحي للعميل",
                created_by_id=created_by_id,
            ))

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر حفظ بيانات العميل")
        return customer

    @staticmethod
    def set_active(customer, is_active):
        customer.is_active = is_active
        db.session.commit()
        return customer

    @staticmethod
    def record_opening_balance(customer, created_by_id):
        if customer.opening_balance == 0:
            return

        db.session.add(CustomerTransaction(
            customer_id=customer.id,
            reference=f"OPEN-{customer.code}",
            transaction_type="opening_balance",
            source_type="customer_opening",
            source_id=customer.id,
            debit_amount=customer.opening_balance if customer.opening_balance > 0 else Decimal("0"),
            credit_amount=abs(customer.opening_balance) if customer.opening_balance < 0 else Decimal("0"),
            description="الرصيد الافتتاحي للعميل",
            created_by_id=created_by_id,
        ))

    @staticmethod
    def account_summary(customer):
        debit = sum((transaction.debit_amount for transaction in customer.transactions), Decimal("0"))
        credit = sum((transaction.credit_amount for transaction in customer.transactions), Decimal("0"))
        sales = debit
        collections = credit
        return {
            "balance": debit - credit,
            "sales": sales,
            "collections": collections,
        }
