import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.branches.models import Branch, Warehouse
from app.modules.expenses.models import Expense, ExpenseCategory, ExpensePayment
from app.modules.purchases.models import PurchaseInvoice, SupplierPayment
from app.modules.purchases.services import PurchaseService
from app.modules.products.models import Product, ProductUnit
from app.modules.suppliers.models import Supplier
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
            Permission(code="purchases.approve", name="Approve purchases", is_active=True),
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
        response = self.client.post(
            "/purchases/payments",
            data={
                "reference": "SP-FLOW",
                "supplier_id": str(self.supplier_id),
                "purchase_invoice_id": str(self.invoice_id),
                "amount": "40",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "instapay",
            },
        )

        self.assertEqual(response.status_code, 302)
        payment = SupplierPayment.query.filter_by(reference="SP-FLOW").one()
        invoice = db.session.get(PurchaseInvoice, self.invoice_id)
        self.assertEqual(payment.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.payment_method, "instapay")
        self.assertEqual(payment.treasury_voucher.status, "approved")
        self.assertEqual(invoice.paid_amount, Decimal("40.0000"))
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
        self.assertEqual(voucher.cashbox_id, self.cashbox_id)
        self.assertEqual(
            TreasuryService.destination_balances(
                "cashbox",
                [db.session.get(Cashbox, self.cashbox_id)],
            )[self.cashbox_id],
            Decimal("-40.0000"),
        )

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
