import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account
from app.modules.accounting.models import Account, JournalEntry
from app.modules.branches.models import Branch, Warehouse
from app.modules.expenses.models import Expense, ExpenseCategory, ExpensePayment
from app.modules.purchases.models import (
    PurchaseInvoice,
    PurchaseOrder,
    SupplierPayment,
    SupplierPaymentAllocation,
)
from app.modules.purchases.services import PurchaseService
from app.modules.products.models import Product, ProductUnit
from app.modules.suppliers.models import Supplier, SupplierTransaction
from app.modules.treasury.models import Cashbox, TreasuryVoucher
from app.modules.treasury.services import TreasuryService
from app.modules.units.models import Unit
from app.modules.users.models import Permission, Role, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class TreasuryPaymentFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        permissions = [
            Permission(code="treasury.view", name="View treasury", is_active=True),
            Permission(code="treasury.manage", name="Manage treasury", is_active=True),
            Permission(code="purchases.pay", name="Pay suppliers", is_active=True),
            Permission(code="purchases.create", name="Create purchases", is_active=True),
            Permission(code="purchases.view", name="View purchases", is_active=True),
            Permission(code="purchases.approve", name="Approve purchases", is_active=True),
            Permission(code="sales.create", name="Create sales", is_active=True),
            Permission(code="expenses.view", name="View expenses", is_active=True),
            Permission(code="expenses.manage", name="Manage expenses", is_active=True),
        ]
        role = Role(code="admin", name="Admin", is_active=True, permissions=permissions)
        user = User(username="flow-admin", full_name="Flow Admin", is_active=True, roles=[role])
        user.set_password("test-password")
        branch = Branch(code="BR-FLOW", name="Main branch", is_active=True)
        cashbox = Cashbox(code="FLOW", name="Main cashbox", is_active=True)
        supplier_payable = Account(
            code="2101",
            name="Accounts payable",
            account_type="liability",
            normal_balance="credit",
            is_active=True,
        )
        accrued_expense = Account(
            code="2102",
            name="Accrued expenses",
            account_type="liability",
            normal_balance="credit",
            is_active=True,
        )
        expense_account = Account(
            code="5100",
            name="Operating expenses",
            account_type="expense",
            normal_balance="debit",
            is_active=True,
        )
        supplier = Supplier(code="SUP-FLOW", name="Test supplier", is_active=True)
        category = ExpenseCategory(code="OPS", name="Operations", account=expense_account, is_active=True)
        db.session.add_all([
            user,
            branch,
            cashbox,
            supplier_payable,
            accrued_expense,
            expense_account,
            supplier,
            category,
        ])
        db.session.flush()
        warehouse = Warehouse(
            code="WH-FLOW",
            name="Main warehouse",
            branch_id=branch.id,
            is_active=True,
        )
        db.session.add(warehouse)
        db.session.flush()
        invoice = PurchaseInvoice(
            reference="PUR-FLOW",
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            payment_type="credit",
            status="approved",
            total_amount=Decimal("100"),
            paid_amount=Decimal("0"),
            created_by_id=user.id,
        )
        expense = Expense(
            reference="EXP-FLOW",
            category=category,
            amount=Decimal("80"),
            tax_amount=Decimal("0"),
            total_amount=Decimal("80"),
            status="approved",
            created_by_id=user.id,
        )
        db.session.add_all([warehouse, invoice, expense])
        db.session.commit()

        self.user_id = user.id
        self.cashbox_id = cashbox.id
        self.supplier_id = supplier.id
        self.invoice_id = invoice.id
        self.expense_id = expense.id
        self.client = self.app.test_client()
        response = self.client.post(
            "/login",
            data={"username": "flow-admin", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_supplier_payment_selects_cashbox_and_links_invoice_and_voucher(self):
        invoice = db.session.get(PurchaseInvoice, self.invoice_id)
        db.session.add(SupplierTransaction(
            supplier_id=self.supplier_id,
            reference=invoice.reference,
            transaction_type="invoice",
            source_type="purchase_invoice",
            source_id=invoice.id,
            debit_amount=Decimal("0"),
            credit_amount=Decimal("100"),
            description="Purchase invoice",
            created_by_id=self.user_id,
        ))
        db.session.commit()

        response = self.client.post(
            "/purchases/payments",
            data={
                "supplier_id": str(self.supplier_id),
                "amount": "40",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "instapay",
            },
        )

        self.assertEqual(response.status_code, 302)
        payment = SupplierPayment.query.order_by(SupplierPayment.id.desc()).first()
        invoice = db.session.get(PurchaseInvoice, self.invoice_id)
        self.assertTrue(payment.reference.startswith("SPAY-"))
        self.assertEqual(payment.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.payment_method, "instapay")
        self.assertEqual(payment.treasury_voucher.status, "approved")
        self.assertEqual(invoice.paid_amount, Decimal("40.0000"))
        self.assertEqual(payment.purchase_invoice_id, invoice.id)
        entry = JournalEntry.query.filter_by(
            source_type="treasury_voucher",
            source_id=payment.treasury_voucher_id,
        ).one()
        self.assertEqual(
            sum((line.debit_amount for line in entry.lines), Decimal("0")),
            sum((line.credit_amount for line in entry.lines), Decimal("0")),
        )

    def test_cash_purchase_invoice_selects_account_and_deducts_its_balance_on_approval(self):
        response = self.client.post(
            "/purchases/invoices/new",
            data={
                "supplier_id": str(self.supplier_id),
                "warehouse_id": str(db.session.get(PurchaseInvoice, self.invoice_id).warehouse_id),
                "payment_type": "cash",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
                "product_names": "Invoice item",
                "product_ids": "",
                "unit_ids": "",
                "unit_codes": "PCS",
                "quantities": "2",
                "unit_costs": "20",
                "sale_prices": "30",
                "minimum_stocks": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        invoice = PurchaseInvoice.query.filter(
            PurchaseInvoice.reference.like("PINV-%")
        ).order_by(PurchaseInvoice.id.desc()).first()
        self.assertEqual(invoice.payment_type, "cash")
        self.assertEqual(invoice.paid_amount, Decimal("40.0000"))
        self.assertEqual(invoice.cashbox_id, self.cashbox_id)
        self.assertEqual(invoice.payment_method, "cash")
        self.assertEqual(TreasuryVoucher.query.count(), 0)

        approval = self.client.post(f"/purchases/invoices/{invoice.id}/approve")

        self.assertEqual(approval.status_code, 302)
        voucher = TreasuryVoucher.query.filter_by(reference=f"SUP-PAY-PAY-{invoice.reference}").one()
        self.assertEqual(voucher.status, "approved")
        self.assertEqual(voucher.voucher_type, "payment")
        purchase_entry = JournalEntry.query.filter_by(
            source_type="purchase_invoice",
            source_id=invoice.id,
        ).one()
        self.assertEqual(purchase_entry.status, "approved")
        self.assertEqual(voucher.cashbox_id, self.cashbox_id)
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("-40.0000"),
        )

        unapproval = self.client.post(f"/purchases/invoices/{invoice.id}/unapprove")
        self.assertEqual(unapproval.status_code, 302)
        self.assertEqual(invoice.status, "draft")
        self.assertEqual(voucher.status, "cancelled")
        self.assertEqual(purchase_entry.status, "reversed")
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("0"),
        )

        reapproval = self.client.post(f"/purchases/invoices/{invoice.id}/approve")
        self.assertEqual(reapproval.status_code, 302)
        self.assertEqual(invoice.status, "paid")
        second_voucher = TreasuryVoucher.query.filter_by(
            reference=f"SUP-PAY-PAY-{invoice.reference}-A2"
        ).one()
        self.assertEqual(second_voucher.status, "approved")
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("-40.0000"),
        )

    def test_kilo_unit_is_available_for_purchase_and_sales(self):
        response = self.client.post(
            "/purchases/invoices/new",
            data={
                "supplier_id": str(self.supplier_id),
                "warehouse_id": str(db.session.get(PurchaseInvoice, self.invoice_id).warehouse_id),
                "payment_type": "credit",
                "product_names": "Rice",
                "product_ids": "",
                "unit_ids": "",
                "unit_codes": "KILO",
                "quantities": "3",
                "unit_costs": "25",
                "sale_prices": "35",
                "minimum_stocks": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        purchase_item = PurchaseInvoice.query.filter(
            PurchaseInvoice.reference.like("PINV-%")
        ).order_by(PurchaseInvoice.id.desc()).one().items[0]
        self.assertEqual(purchase_item.unit.name, "ك")
        self.assertEqual(purchase_item.product.base_unit.name, "ك")

        hidden_search = self.client.get(
            "/sales/invoices/products-search?q=Rice"
        )
        self.assertEqual(hidden_search.status_code, 200)
        self.assertEqual(hidden_search.get_json()["products"], [])

        if Account.query.filter_by(code="1301").first() is None:
            db.session.add(Account(
                code="1301",
                name="Inventory",
                account_type="asset",
                normal_balance="debit",
                is_active=True,
            ))
            db.session.commit()
        approval = self.client.post(f"/purchases/invoices/{purchase_item.purchase_invoice_id}/approve")
        self.assertEqual(approval.status_code, 302)

        search_response = self.client.get(
            "/sales/invoices/products-search?q=Rice"
        )
        self.assertEqual(search_response.status_code, 200)
        product = search_response.get_json()["products"][0]
        self.assertIn("ك", [unit["unit_name"] for unit in product["units"]])

    def test_purchase_entry_creates_invoice_and_approves_it_without_separate_order_flow(self):
        form_response = self.client.get("/purchases/orders/new")
        self.assertEqual(form_response.status_code, 200)
        self.assertIn("إنشاء فاتورة مشتريات".encode(), form_response.data)

        response = self.client.post(
            "/purchases/orders/new",
            data={
                "supplier_id": str(self.supplier_id),
                "warehouse_id": str(db.session.get(PurchaseInvoice, self.invoice_id).warehouse_id),
                "payment_type": "cash",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
                "product_names": "Unified invoice item",
                "product_ids": "",
                "unit_ids": "",
                "unit_codes": "PCS",
                "quantities": "2",
                "unit_costs": "20",
                "sale_prices": "30",
                "minimum_stocks": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        invoice = PurchaseInvoice.query.filter(
            PurchaseInvoice.reference.like("PINV-%")
        ).order_by(PurchaseInvoice.id.desc()).first()
        self.assertIsNotNone(invoice)
        order = db.session.get(PurchaseOrder, invoice.purchase_order_id)
        self.assertIsNotNone(order)
        self.assertEqual(invoice.total_amount, Decimal("40.0000"))
        self.assertEqual(invoice.paid_amount, Decimal("40.0000"))
        self.assertEqual(response.location, f"/purchases/invoices/{invoice.id}")
        self.assertEqual(TreasuryVoucher.query.count(), 0)

        approval = self.client.post(f"/purchases/orders/{order.id}/approve")

        self.assertEqual(approval.status_code, 302)
        self.assertEqual(order.status, "approved")
        self.assertEqual(invoice.status, "paid")
        self.assertEqual(TreasuryVoucher.query.count(), 1)
        voucher = TreasuryVoucher.query.one()
        self.assertEqual(voucher.cashbox_id, self.cashbox_id)
        self.assertEqual(voucher.amount, Decimal("40.0000"))
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("-40.0000"),
        )

        unapproval = self.client.post(f"/purchases/invoices/{invoice.id}/unapprove")
        self.assertEqual(unapproval.status_code, 302)
        self.assertEqual(invoice.status, "draft")
        self.assertEqual(order.status, "draft")
        self.assertEqual(order.items[0].received_quantity, Decimal("0"))

        reapproval = self.client.post(f"/purchases/orders/{order.id}/approve")
        self.assertEqual(reapproval.status_code, 302)
        self.assertEqual(order.status, "approved")
        self.assertEqual(invoice.status, "paid")

    def test_credit_purchase_entry_allows_partial_payment(self):
        response = self.client.post(
            "/purchases/orders/new",
            data={
                "supplier_id": str(self.supplier_id),
                "warehouse_id": str(db.session.get(PurchaseInvoice, self.invoice_id).warehouse_id),
                "payment_type": "credit",
                "paid_amount": "12",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "instapay",
                "product_names": "Partial payment item",
                "product_ids": "",
                "unit_ids": "",
                "unit_codes": "PCS",
                "quantities": "2",
                "unit_costs": "20",
                "sale_prices": "30",
                "minimum_stocks": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        invoice = PurchaseInvoice.query.filter(
            PurchaseInvoice.reference.like("PINV-%")
        ).order_by(PurchaseInvoice.id.desc()).first()
        self.assertEqual(invoice.payment_type, "credit")
        self.assertEqual(invoice.paid_amount, Decimal("12.0000"))
        self.client.post(f"/purchases/orders/{invoice.purchase_order_id}/approve")
        self.assertEqual(invoice.status, "approved")
        self.assertEqual(TreasuryVoucher.query.count(), 1)
        self.assertEqual(TreasuryVoucher.query.one().amount, Decimal("12.0000"))
        self.assertEqual(invoice.total_amount - invoice.paid_amount, Decimal("28.0000"))

    def test_supplier_payment_auto_allocates_oldest_invoices_and_prints_receipt(self):
        first_invoice = db.session.get(PurchaseInvoice, self.invoice_id)
        second_invoice = PurchaseInvoice(
            reference="PUR-FLOW-SECOND",
            supplier_id=self.supplier_id,
            warehouse_id=first_invoice.warehouse_id,
            payment_type="credit",
            status="approved",
            total_amount=Decimal("50"),
            paid_amount=Decimal("0"),
            created_by_id=self.user_id,
        )
        db.session.add(second_invoice)
        db.session.flush()
        db.session.add_all([
            SupplierTransaction(
                supplier_id=self.supplier_id,
                reference=first_invoice.reference,
                transaction_type="invoice",
                source_type="purchase_invoice",
                source_id=first_invoice.id,
                debit_amount=Decimal("0"),
                credit_amount=Decimal("100"),
                description="Purchase invoice",
                created_by_id=self.user_id,
            ),
            SupplierTransaction(
                supplier_id=self.supplier_id,
                reference=second_invoice.reference,
                transaction_type="invoice",
                source_type="purchase_invoice",
                source_id=second_invoice.id,
                debit_amount=Decimal("0"),
                credit_amount=Decimal("50"),
                description="Purchase invoice",
                created_by_id=self.user_id,
            ),
        ])
        db.session.commit()

        form_response = self.client.get(
            f"/purchases/suppliers/{self.supplier_id}/payments/new"
        )
        self.assertEqual(form_response.status_code, 200)
        self.assertIn("سداد دفعة مورد".encode(), form_response.data)

        response = self.client.post(
            f"/purchases/suppliers/{self.supplier_id}/payments/new",
            data={
                "amount": "125",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
                "notes": "Supplier payment",
            },
        )

        self.assertEqual(response.status_code, 302)
        payment = SupplierPayment.query.order_by(SupplierPayment.id.desc()).first()
        self.assertEqual(response.location, f"/purchases/payments/{payment.id}/print")
        self.assertTrue(payment.reference.startswith("SPAY-"))
        self.assertEqual(payment.balance_before, Decimal("150.0000"))
        self.assertEqual(payment.balance_after, Decimal("25.0000"))
        self.assertEqual(first_invoice.paid_amount, Decimal("100.0000"))
        self.assertEqual(first_invoice.status, "paid")
        self.assertEqual(second_invoice.paid_amount, Decimal("25.0000"))
        allocations = SupplierPaymentAllocation.query.filter_by(
            payment_id=payment.id
        ).order_by(SupplierPaymentAllocation.id).all()
        self.assertEqual(
            [(allocation.purchase_invoice_id, allocation.amount) for allocation in allocations],
            [
                (first_invoice.id, Decimal("100.0000")),
                (second_invoice.id, Decimal("25.0000")),
            ],
        )
        self.assertEqual(payment.treasury_voucher.status, "approved")
        self.assertEqual(payment.treasury_voucher.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.treasury_voucher.amount, Decimal("125.0000"))

        receipt_response = self.client.get(response.location)
        self.assertEqual(receipt_response.status_code, 200)
        self.assertIn(payment.reference.encode(), receipt_response.data)
        self.assertIn("طباعة سند الدفع".encode(), receipt_response.data)

    def test_expense_form_generates_reference_and_deducts_selected_account(self):
        form_response = self.client.get("/expenses")
        self.assertEqual(form_response.status_code, 200)
        self.assertIn("name=\"expense_type\"".encode(), form_response.data)
        self.assertIn("name=\"destination\"".encode(), form_response.data)
        self.assertNotIn("name=\"tax_amount\"".encode(), form_response.data)
        self.assertNotIn("name=\"category_id\"".encode(), form_response.data)

        response = self.client.post(
            "/expenses",
            data={
                "expense_type": "فاتورة كهرباء",
                "expense_account_id": str(
                    ExpenseCategory.query.filter_by(code="OPS").one().account_id
                ),
                "amount": "55",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
            },
        )

        self.assertEqual(response.status_code, 200)
        expense = Expense.query.filter_by(description="فاتورة كهرباء").one()
        payment = ExpensePayment.query.filter_by(expense_id=expense.id).one()
        self.assertTrue(expense.reference.startswith("EXP-"))
        self.assertEqual(expense.category_id, None)
        self.assertEqual(expense.expense_account_id, ExpenseCategory.query.filter_by(code="OPS").one().account_id)
        self.assertEqual(expense.tax_amount, Decimal("0"))
        self.assertEqual(expense.total_amount, Decimal("55.0000"))
        self.assertEqual(payment.amount, Decimal("55.0000"))
        self.assertEqual(payment.status, "approved")
        self.assertEqual(payment.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.treasury_voucher.status, "approved")
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("-55.0000"),
        )
        self.assertIn("فاتورة كهرباء".encode(), response.data)

    def test_purchase_invoice_advance_payment_does_not_increase_paid_amount_twice(self):
        invoice = db.session.get(PurchaseInvoice, self.invoice_id)
        invoice.paid_amount = Decimal("40")
        payment = SupplierPayment(
            reference="SP-ADVANCE",
            supplier_id=self.supplier_id,
            purchase_invoice_id=invoice.id,
            amount=Decimal("40"),
            payment_method="cash",
            cashbox_id=self.cashbox_id,
            status="draft",
            created_by_id=self.user_id,
        )
        db.session.add(payment)
        db.session.flush()

        PurchaseService.create_payment(
            payment,
            self.user_id,
            update_invoice=False,
            commit=False,
        )
        invoice.treasury_voucher_id = payment.treasury_voucher_id
        db.session.commit()

        self.assertEqual(invoice.paid_amount, Decimal("40"))
        self.assertEqual(invoice.treasury_voucher_id, payment.treasury_voucher_id)
        self.assertEqual(payment.treasury_voucher.status, "approved")

    def test_expense_payment_selects_destination_and_creates_voucher(self):
        response = self.client.post(
            "/expenses/payments",
            data={
                "reference": "EP-FLOW",
                "expense_id": str(self.expense_id),
                "amount": "30",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
            },
        )

        self.assertEqual(response.status_code, 200)
        payment = ExpensePayment.query.filter_by(reference="EP-FLOW").one()
        self.assertEqual(payment.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.status, "approved")
        self.assertEqual(payment.treasury_voucher.status, "approved")
        entry = JournalEntry.query.filter_by(
            source_type="treasury_voucher",
            source_id=payment.treasury_voucher_id,
        ).one()
        self.assertEqual(
            sum((line.debit_amount for line in entry.lines), Decimal("0")),
            sum((line.credit_amount for line in entry.lines), Decimal("0")),
        )


if __name__ == "__main__":
    unittest.main()
