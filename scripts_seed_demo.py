"""Add an idempotent, clearly marked demo dataset to the current database."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry, JournalEntryLine
from app.modules.accounting.services import AccountingService
from app.modules.branches.models import Branch, Warehouse
from app.modules.customers.models import Customer, CustomerCategory
from app.modules.expenses.models import Expense, ExpenseCategory, ExpensePayment
from app.modules.expenses.services import ExpenseService
from app.modules.products.models import Brand, Product, ProductBarcode, ProductUnit
from app.modules.purchases.models import (
    GoodsReceiving,
    GoodsReceivingLine,
    PurchaseInvoice,
    PurchaseInvoiceItem,
    SupplierPayment,
)
from app.modules.purchases.services import PurchaseService
from app.modules.sales.models import (
    CustomerPayment,
    Quotation,
    QuotationItem,
    SalesInvoice,
    SalesInvoiceItem,
    SalesOrder,
    SalesOrderItem,
)
from app.modules.sales.services import SalesService
from app.modules.settings.services import SettingsService
from app.modules.suppliers.models import Supplier
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryVoucher
from app.modules.units.models import Unit
from app.modules.users.models import User


def get_or_create(model, lookup, defaults):
    item = model.query.filter_by(**lookup).first()
    if item is None:
        item = model(**lookup, **defaults)
        db.session.add(item)
        db.session.flush()
    return item


def seed():
    admin = User.query.filter_by(username="admin").first()
    if admin is None:
        raise RuntimeError("حساب admin غير موجود؛ لم تتم إضافة بيانات.")

    branch = get_or_create(
        Branch,
        {"code": "DEMO-BRANCH"},
        {"name": "فرع تجريبي", "address": "بيانات اختبارية", "is_active": True},
    )
    if branch not in admin.allowed_branches:
        admin.allowed_branches.append(branch)
    if admin.branch_id is None:
        admin.branch = branch

    main_warehouse = get_or_create(
        Warehouse,
        {"code": "DEMO-MAIN"},
        {"branch_id": branch.id, "name": "مخزن تجريبي رئيسي", "location": "الفرع التجريبي", "is_active": True},
    )
    unit = get_or_create(
        Unit,
        {"code": "PCS"},
        {"name": "قطعة", "symbol": "قطعة", "decimal_places": 0, "is_active": True},
    )
    brand = get_or_create(Brand, {"name": "علامة تجريبية"}, {"is_active": True})

    products = []
    product_specs = (
        ("مخدة قطن", "75.00", "125.00"),
        ("بطانية خفيفة", "190.00", "285.00"),
        ("منشفة قطن", "42.00", "70.00"),
        ("غطاء سرير", "260.00", "390.00"),
        ("طقم ملاعق", "95.00", "150.00"),
        ("حافظة طعام", "55.00", "90.00"),
        ("كوب زجاجي", "18.00", "32.00"),
        ("منظف أرضيات", "24.00", "40.00"),
        ("سائل أطباق", "20.00", "35.00"),
        ("مناديل ورقية", "16.00", "27.00"),
        ("مفرش طاولة", "110.00", "175.00"),
        ("علبة تخزين", "48.00", "79.00"),
    )
    for index, (name, cost, price) in enumerate(product_specs, start=1):
        code = f"DEMO-PRD-{index:03d}"
        product = get_or_create(
            Product,
            {"code": code},
            {
                "name": name,
                "brand_id": brand.id,
                "base_unit_id": unit.id,
                "cost_price": Decimal(cost),
                "sale_price": Decimal(price),
                "minimum_stock": Decimal("5"),
                "description": "بيانات تجريبية للاختبار فقط",
                "is_active": True,
            },
        )
        if not ProductUnit.query.filter_by(product_id=product.id, unit_id=unit.id).first():
            db.session.add(ProductUnit(
                product_id=product.id,
                unit_id=unit.id,
                conversion_factor=Decimal("1"),
                is_base_unit=True,
                is_purchase_unit=True,
                is_sale_unit=True,
            ))
        barcode = f"299900000{index:04d}"
        if not ProductBarcode.query.filter_by(barcode=barcode).first():
            db.session.add(ProductBarcode(
                product_id=product.id,
                unit_id=unit.id,
                barcode=barcode,
                is_primary=True,
                is_active=True,
            ))
        products.append(product)
    db.session.flush()

    customer_category = get_or_create(
        CustomerCategory, {"name": "عملاء تجريبيون"}, {"is_active": True}
    )
    customers = []
    customer_specs = (
        ("شركة النخبة التجريبية", "company"),
        ("فندق النيل التجريبي", "hotel"),
        ("مطعم الواحة التجريبي", "restaurant"),
        ("مؤسسة المستقبل التجريبية", "company"),
        ("عميل تجريبي 05", "individual"),
        ("عميل تجريبي 06", "individual"),
        ("عميل تجريبي 07", "individual"),
        ("عميل تجريبي 08", "individual"),
    )
    for index, (name, customer_type) in enumerate(customer_specs, start=1):
        customers.append(get_or_create(
            Customer,
            {"code": f"DEMO-CUS-{index:03d}"},
            {
                "name": name,
                "customer_type": customer_type,
                "company_name": name if customer_type != "individual" else None,
                "phone": f"0100000{index:04d}",
                "email": f"customer{index}@example.com",
                "address": "عنوان تجريبي",
                "price_group": "تجريبي",
                "credit_limit": Decimal("25000"),
                "payment_terms": "بيانات اختبارية",
                "payment_days": 30,
                "category_id": customer_category.id,
                "is_active": True,
            },
        ))

    suppliers = []
    for index, name in enumerate(
        ("مورد المفروشات التجريبي", "مورد الأدوات التجريبي", "مورد المنظفات التجريبي", "مورد عام تجريبي"),
        start=1,
    ):
        suppliers.append(get_or_create(
            Supplier,
            {"code": f"DEMO-SUP-{index:03d}"},
            {
                "name": name,
                "contact_person": "مسؤول تجريبي",
                "phone": f"0110000{index:04d}",
                "email": f"supplier{index}@example.com",
                "address": "عنوان تجريبي",
                "payment_terms": "بيانات اختبارية",
                "credit_limit": Decimal("50000"),
                "is_active": True,
            },
        ))

    # Create test purchasing documents and receive them through the inventory service.
    for batch in range(2):
        reference = f"DEMO-PI-{batch + 1:03d}"
        invoice = PurchaseInvoice.query.filter_by(reference=reference).first()
        if invoice is None:
            selected = products[batch * 6:(batch + 1) * 6]
            invoice = PurchaseInvoice(
                reference=reference,
                supplier_id=suppliers[batch].id,
                warehouse_id=main_warehouse.id,
                payment_type="credit",
                status="draft",
                subtotal=Decimal("0"),
                total_amount=Decimal("0"),
                paid_amount=Decimal("0"),
                created_by_id=admin.id,
            )
            db.session.add(invoice)
            db.session.flush()
            total = Decimal("0")
            for product in selected:
                qty = Decimal("60")
                line_total = qty * product.cost_price
                db.session.add(PurchaseInvoiceItem(
                    purchase_invoice_id=invoice.id,
                    product_id=product.id,
                    unit_id=unit.id,
                    quantity=qty,
                    received_quantity=Decimal("0"),
                    unit_cost=product.cost_price,
                    discount_amount=Decimal("0"),
                    tax_amount=Decimal("0"),
                    line_total=line_total,
                ))
                total += line_total
            invoice.subtotal = total
            invoice.total_amount = total
            db.session.flush()
        if invoice.status == "draft":
            PurchaseService.approve_invoice(invoice, admin.id)
        receiving = GoodsReceiving.query.filter_by(purchase_invoice_id=invoice.id).first()
        if receiving is None:
            receiving = GoodsReceiving(
                reference=f"DEMO-GR-{batch + 1:03d}",
                purchase_invoice_id=invoice.id,
                warehouse_id=main_warehouse.id,
                status="draft",
                created_by_id=admin.id,
            )
            db.session.add(receiving)
            db.session.flush()
            for item in invoice.items:
                if item.received_quantity == 0:
                    db.session.add(GoodsReceivingLine(
                        goods_receiving_id=receiving.id,
                        purchase_invoice_item_id=item.id,
                        quantity=item.quantity,
                    ))
            db.session.flush()
        if receiving.status == "draft":
            PurchaseService.approve_receiving(receiving, admin.id)

    # Seed quotations, sales orders, and approved sales through the regular workflow.
    for index in range(1, 4):
        reference = f"DEMO-QT-{index:03d}"
        if not Quotation.query.filter_by(reference=reference).first():
            product = products[index - 1]
            total = product.sale_price * Decimal("2")
            quotation = Quotation(
                reference=reference,
                customer_id=customers[index - 1].id,
                warehouse_id=main_warehouse.id,
                status="draft",
                total_amount=total,
                created_by_id=admin.id,
                valid_until=datetime.now(timezone.utc) + timedelta(days=14),
            )
            db.session.add(quotation)
            db.session.flush()
            db.session.add(QuotationItem(
                quotation_id=quotation.id,
                product_id=product.id,
                unit_id=unit.id,
                quantity=Decimal("2"),
                unit_price=product.sale_price,
                discount_amount=Decimal("0"),
                tax_amount=Decimal("0"),
                line_total=total,
            ))

    if not SalesOrder.query.filter_by(reference="DEMO-SO-001").first():
        quotation = Quotation.query.filter_by(reference="DEMO-QT-001").first()
        product = products[0]
        order = SalesOrder(
            reference="DEMO-SO-001",
            quotation_id=quotation.id if quotation else None,
            customer_id=customers[0].id,
            warehouse_id=main_warehouse.id,
            status="draft",
            total_amount=product.sale_price * Decimal("3"),
            created_by_id=admin.id,
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(SalesOrderItem(
            sales_order_id=order.id,
            product_id=product.id,
            unit_id=unit.id,
            quantity=Decimal("3"),
            unit_price=product.sale_price,
            discount_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            line_total=product.sale_price * Decimal("3"),
        ))

    for index in range(1, 7):
        reference = f"DEMO-SI-{index:03d}"
        invoice = SalesInvoice.query.filter_by(reference=reference).first()
        if invoice is None:
            product = products[(index - 1) % len(products)]
            quantity = Decimal("2")
            total = product.sale_price * quantity
            payment_type = "cash" if index % 2 == 0 else "credit"
            invoice = SalesInvoice(
                reference=reference,
                customer_id=customers[(index - 1) % len(customers)].id,
                warehouse_id=main_warehouse.id,
                status="draft",
                payment_type=payment_type,
                subtotal=total,
                total_amount=total,
                paid_amount=total if payment_type == "cash" else Decimal("0"),
                created_by_id=admin.id,
                due_date=datetime.now(timezone.utc) + timedelta(days=30),
            )
            db.session.add(invoice)
            db.session.flush()
            db.session.add(SalesInvoiceItem(
                sales_invoice_id=invoice.id,
                product_id=product.id,
                unit_id=unit.id,
                quantity=quantity,
                unit_price=product.sale_price,
                unit_cost=product.cost_price,
                discount_amount=Decimal("0"),
                tax_amount=Decimal("0"),
                line_total=total,
                cost_total=product.cost_price * quantity,
            ))
            db.session.flush()
        if invoice.status == "draft":
            SalesService.approve_invoice(invoice, admin.id)

    accounts = {}
    account_specs = (
        ("1000", "الصندوق التجريبي", "asset", "debit"),
        ("1201", "العملاء", "asset", "debit"),
        ("2101", "الموردون", "liability", "credit"),
        ("2102", "المصروفات المستحقة", "liability", "credit"),
        ("3000", "رأس المال التجريبي", "equity", "credit"),
        ("4000", "إيرادات المبيعات", "income", "credit"),
        ("5000", "مصروفات تشغيلية", "expense", "debit"),
        ("CASH-DEMO-CASH", "خزينة تجريبية", "asset", "debit"),
        ("BANK-DEMO-BANK", "بنك تجريبي", "asset", "debit"),
    )
    for code, name, account_type, normal_balance in account_specs:
        accounts[code] = get_or_create(
            Account,
            {"code": code},
            {"name": name, "account_type": account_type, "normal_balance": normal_balance, "is_active": True},
        )

    cashbox = get_or_create(
        Cashbox, {"code": "DEMO-CASH"},
        {"name": "خزينة تجريبية", "opening_balance": Decimal("50000"), "is_active": True},
    )
    bank = get_or_create(
        BankAccount, {"code": "DEMO-BANK"},
        {
            "name": "حساب بنكي تجريبي",
            "bank_name": "بنك تجريبي",
            "account_number": "DEMO-ACCOUNT",
            "opening_balance": Decimal("100000"),
            "is_active": True,
        },
    )

    opening_entry = JournalEntry.query.filter_by(
        source_type="demo_opening_balance", source_id=1
    ).first()
    if opening_entry is None:
        opening_entry = AccountingService.create_entry(
            reference="DEMO-JE-OPENING",
            description="قيد افتتاحي تجريبي متوازن",
            source_type="demo_opening_balance",
            source_id=1,
            lines=(
                {"account_id": accounts["CASH-DEMO-CASH"].id, "debit": "50000", "credit": "0"},
                {"account_id": accounts["BANK-DEMO-BANK"].id, "debit": "100000", "credit": "0"},
                {"account_id": accounts["3000"].id, "debit": "0", "credit": "150000"},
            ),
            created_by_id=admin.id,
        )
        AccountingService.approve_entry(opening_entry, admin.id)

    expense_category = get_or_create(
        ExpenseCategory,
        {"code": "DEMO-EXP-UTIL"},
        {"name": "مرافق تجريبية", "account_id": accounts["5000"].id, "is_active": True},
    )
    expense = Expense.query.filter_by(reference="DEMO-EXP-001").first()
    if expense is None:
        expense = Expense(
            reference="DEMO-EXP-001",
            category_id=expense_category.id,
            amount=Decimal("1250"),
            tax_amount=Decimal("0"),
            total_amount=Decimal("1250"),
            description="مصروف مرافق تجريبي",
            status="draft",
            created_by_id=admin.id,
        )
        db.session.add(expense)
        db.session.flush()
    if expense.status == "draft":
        ExpenseService.approve_expense(expense, admin.id)
    expense_payment = ExpensePayment.query.filter_by(reference="DEMO-EXPP-001").first()
    if expense_payment is None:
        expense_payment = ExpensePayment(
            reference="DEMO-EXPP-001",
            expense_id=expense.id,
            cashbox_id=cashbox.id,
            amount=Decimal("750"),
            status="draft",
            created_by_id=admin.id,
        )
        db.session.add(expense_payment)
        db.session.flush()
    if expense_payment.status == "draft":
        ExpenseService.approve_payment(expense_payment, admin.id)

    if not TreasuryVoucher.query.filter_by(reference="DEMO-TV-001").first():
        db.session.add(TreasuryVoucher(
            reference="DEMO-TV-001",
            voucher_type="receipt",
            party_type="customer",
            party_id=customers[0].id,
            cashbox_id=cashbox.id,
            amount=Decimal("500"),
            status="draft",
            description="سند قبض تجريبي مسودة",
            created_by_id=admin.id,
        ))

    SettingsService.log(
        "seed_demo",
        "demo_dataset",
        details="تمت إضافة بيانات تجريبية مترابطة مع الحفاظ على البيانات الحالية",
        user_id=admin.id,
    )
    db.session.commit()

    return {
        "branch": branch.name,
        "warehouses": 1,
        "products": len(products),
        "customers": len(customers),
        "suppliers": len(suppliers),
        "sales_invoices": 6,
        "purchase_invoices": 2,
        "sample_quotation_and_order": True,
        "cashbox": cashbox.name,
        "bank": bank.name,
        "sample_expense_and_journal": True,
    }


if __name__ == "__main__":
    application = create_app()
    with application.app_context():
        summary = seed()
        print("تمت إضافة/تأكيد البيانات التجريبية دون حذف البيانات الحالية:")
        for label, value in summary.items():
            print(f"- {label}: {value}")
