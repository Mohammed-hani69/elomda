from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.customers.models import Customer, CustomerCategory, CustomerTransaction
from app.modules.sales.models import CustomerPayment, CustomerPaymentAllocation, SalesInvoice
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryVoucher
from app.modules.treasury.services import TreasuryError, TreasuryService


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
        name = " ".join(data.get("name", "").split())
        customer_type = data.get("customer_type", "individual")
        if not name:
            raise ValueError("اسم العميل مطلوب")

        customer = Customer(
            code=f"TMP-{uuid4().hex}",
            name=name,
            customer_type=customer_type,
            company_name=data.get("company_name", "").strip() or None,
            contact_person=data.get("contact_person", "").strip() or None,
            phone=data.get("phone", "").strip() or None,
            address=data.get("address", "").strip() or None,
            credit_limit=CustomerService.decimal(data.get("credit_limit"), "حد الائتمان"),
            payment_terms=data.get("payment_terms", "").strip() or None,
            payment_days=int(data.get("payment_days") or 0),
            opening_balance=Decimal("0"),
        )

        if customer.payment_days < 0:
            raise ValueError("فترة السداد لا يمكن أن تكون سالبة")

        db.session.add(customer)
        try:
            db.session.flush()
            sequence = customer.id
            while True:
                code = f"CUS-{sequence:05d}"
                if not Customer.query.filter_by(code=code).first():
                    customer.code = code
                    break
                sequence += 1
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر إنشاء رمز فريد للعميل، حاول مرة أخرى")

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


class CustomerPaymentService:
    @staticmethod
    def register_payment(customer, amount_value, destination, notes, created_by_id):
        try:
            amount = Decimal(str(amount_value or ""))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError("أدخل مبلغًا صحيحًا")
        if not amount.is_finite() or amount <= 0:
            raise ValueError("مبلغ الدفعة يجب أن يكون أكبر من صفر")
        if amount.as_tuple().exponent < -4 or amount >= Decimal("100000000000000"):
            raise ValueError("مبلغ الدفعة يجب ألا يتجاوز 14 خانة صحيحة و4 خانات عشرية")

        locked_customer = Customer.query.filter_by(id=customer.id).with_for_update().first()
        if locked_customer is None:
            raise ValueError("العميل غير موجود")

        balance_before = db.session.query(
            func.coalesce(func.sum(CustomerTransaction.debit_amount - CustomerTransaction.credit_amount), 0)
        ).filter(CustomerTransaction.customer_id == customer.id).scalar()
        balance_before = Decimal(str(balance_before or "0"))
        if balance_before <= 0:
            raise ValueError("لا يوجد رصيد مستحق على هذا العميل")
        if amount > balance_before:
            raise ValueError(f"مبلغ الدفعة يتجاوز الرصيد المستحق ({balance_before})")

        try:
            destination_type, destination_id_text = destination.split(":", 1)
            destination_id = int(destination_id_text)
        except (AttributeError, ValueError):
            raise ValueError("اختر خزينة أو حسابًا بنكيًا صالحًا")

        if destination_type == "cashbox":
            cashbox = Cashbox.query.filter_by(id=destination_id, is_active=True).first()
            if cashbox is None:
                raise ValueError("الخزينة المختارة غير موجودة أو غير نشطة")
            cashbox_id, bank_account_id = cashbox.id, None
            payment_method = "cash"
        elif destination_type == "bank":
            bank = BankAccount.query.filter_by(id=destination_id, is_active=True).first()
            if bank is None:
                raise ValueError("الحساب البنكي المختار غير موجود أو غير نشط")
            cashbox_id, bank_account_id = None, bank.id
            payment_method = "bank"
        else:
            raise ValueError("اختر خزينة أو حسابًا بنكيًا صالحًا")

        treasury_account_id = TreasuryService._treasury_account_id(cashbox_id, bank_account_id)
        party_account_id = TreasuryService._party_account_id("customer")
        if treasury_account_id is None or party_account_id is None:
            raise TreasuryError("تأكد من ربط الخزينة أو البنك وحساب العملاء بدليل الحسابات")

        invoices = SalesInvoice.query.filter(
            SalesInvoice.customer_id == customer.id,
            SalesInvoice.status.in_(("approved", "paid")),
            SalesInvoice.total_amount > SalesInvoice.paid_amount,
        ).order_by(SalesInvoice.created_at.asc(), SalesInvoice.id.asc()).with_for_update().all()
        invoice_balance = sum(
            (invoice.total_amount - invoice.paid_amount for invoice in invoices),
            Decimal("0"),
        )
        if amount > invoice_balance:
            raise ValueError(
                f"مبلغ الدفعة يتجاوز مجموع أرصدة الفواتير المستحقة ({invoice_balance})"
            )

        payment = CustomerPayment(
            reference=f"TMP-{uuid4().hex}",
            customer_id=customer.id,
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_before - amount,
            payment_method=payment_method,
            notes=(notes or "").strip() or None,
            created_by_id=created_by_id,
        )
        db.session.add(payment)
        db.session.flush()
        payment.reference = f"RCPT-{datetime.now().strftime('%Y%m%d')}-{payment.id:06d}"

        remaining = amount
        allocations = []
        for invoice in invoices:
            if remaining == 0:
                break
            due = invoice.total_amount - invoice.paid_amount
            applied = min(remaining, due)
            invoice.paid_amount += applied
            if invoice.paid_amount == invoice.total_amount:
                invoice.status = "paid"
            allocations.append(CustomerPaymentAllocation(
                payment_id=payment.id,
                sales_invoice_id=invoice.id,
                amount=applied,
            ))
            remaining -= applied

        if remaining != 0:
            raise ValueError("تعذر توزيع كامل مبلغ الدفعة على الفواتير المستحقة")

        db.session.add_all(allocations)
        db.session.add(CustomerTransaction(
            customer_id=customer.id,
            reference=payment.reference,
            transaction_type="customer_payment",
            source_type="customer_payment",
            source_id=payment.id,
            debit_amount=Decimal("0"),
            credit_amount=amount,
            description="تحصيل دفعة من العميل",
            created_by_id=created_by_id,
        ))

        voucher = TreasuryVoucher(
            reference=payment.reference,
            voucher_type="receipt",
            party_type="customer",
            party_id=customer.id,
            cashbox_id=cashbox_id,
            bank_account_id=bank_account_id,
            amount=amount,
            status="draft",
            description=f"تحصيل من العميل {customer.name}",
            created_by_id=created_by_id,
        )
        db.session.add(voucher)
        db.session.flush()
        payment.treasury_voucher_id = voucher.id

        try:
            TreasuryService.approve_voucher(voucher, created_by_id, commit=False)
            db.session.commit()
        except (IntegrityError, TreasuryError) as error:
            db.session.rollback()
            if isinstance(error, IntegrityError):
                raise ValueError("تعذر حفظ سند القبض بسبب تعارض في البيانات")
            raise
        return payment
