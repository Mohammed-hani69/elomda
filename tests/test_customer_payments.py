import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.branches.models import Branch, Warehouse
from app.modules.customers.models import Customer, CustomerTransaction
from app.modules.sales.models import (
    CustomerPayment,
    CustomerPaymentAllocation,
    SalesInvoice,
)
from app.modules.treasury.models import Cashbox, TreasuryVoucher
from app.modules.users.models import Permission, Role, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class CustomerPaymentTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        permission = Permission(code="sales.collect", name="Collect customer payments", is_active=True)
        role = Role(code="admin", name="Admin", is_active=True)
        role.permissions.append(permission)
        user = User(username="payment-admin", full_name="Payment Admin", is_active=True)
        user.set_password("test-password")
        user.roles.append(role)
        customer = Customer(code="CUS-00001", name="Test Customer", customer_type="company")
        branch = Branch(code="BR-00001", name="Main branch", is_active=True)
        receivables = Account(
            code="1201",
            name="Accounts receivable",
            account_type="asset",
            normal_balance="debit",
            is_active=True,
        )
        cash_account = Account(
            code="CASH-CASH1",
            name="Main cashbox",
            account_type="asset",
            normal_balance="debit",
            is_active=True,
        )
        cashbox = Cashbox(code="CASH1", name="Main cashbox", is_active=True)
        db.session.add_all([user, customer, branch, receivables, cash_account, cashbox])
        db.session.flush()
        warehouse = Warehouse(
            code="WH-00001",
            name="Main warehouse",
            branch_id=branch.id,
            is_active=True,
        )
        db.session.add(warehouse)
        db.session.flush()

        self.user_id = user.id
        self.customer_id = customer.id
        self.warehouse_id = warehouse.id
        self.cashbox_id = cashbox.id
        db.session.commit()
        self.client = self.app.test_client()
        response = self.client.post(
            "/login",
            data={"username": "payment-admin", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def add_invoice(self, reference, amount):
        invoice = SalesInvoice(
            reference=reference,
            customer_id=self.customer_id,
            warehouse_id=self.warehouse_id,
            status="approved",
            payment_type="credit",
            total_amount=Decimal(amount),
            created_by_id=self.user_id,
        )
        db.session.add(invoice)
        db.session.flush()
        db.session.add(CustomerTransaction(
            customer_id=self.customer_id,
            reference=reference,
            transaction_type="invoice",
            source_type="sales_invoice",
            source_id=invoice.id,
            debit_amount=Decimal(amount),
            credit_amount=Decimal("0"),
            description="Sales invoice",
            created_by_id=self.user_id,
        ))
        db.session.commit()
        return invoice

    def test_partial_payment_allocates_oldest_invoice_and_issues_balanced_receipt(self):
        oldest = self.add_invoice("INV-OLD", "100000")
        newest = self.add_invoice("INV-NEW", "50000")

        response = self.client.post(
            f"/customers/{self.customer_id}/payments/new",
            data={
                "amount": "50000",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "instapay",
            },
        )

        self.assertEqual(response.status_code, 302)
        payment = CustomerPayment.query.one()
        self.assertEqual(payment.amount, Decimal("50000.0000"))
        self.assertEqual(payment.balance_before, Decimal("150000.0000"))
        self.assertEqual(payment.balance_after, Decimal("100000.0000"))
        self.assertEqual(payment.treasury_voucher.status, "approved")
        self.assertEqual(payment.treasury_voucher.cashbox_id, self.cashbox_id)
        self.assertEqual(payment.treasury_voucher.payment_method, "instapay")
        self.assertEqual(oldest.paid_amount, Decimal("50000.0000"))
        self.assertEqual(newest.paid_amount, Decimal("0.0000"))
        self.assertEqual(payment.allocations[0].sales_invoice_id, oldest.id)
        self.assertEqual(payment.allocations[0].amount, Decimal("50000.0000"))

        transaction = CustomerTransaction.query.filter_by(
            source_type="customer_payment",
            source_id=payment.id,
        ).one()
        self.assertEqual(transaction.credit_amount, Decimal("50000.0000"))
        entry = JournalEntry.query.filter_by(
            source_type="treasury_voucher",
            source_id=payment.treasury_voucher_id,
        ).one()
        self.assertEqual(
            sum((line.debit_amount for line in entry.lines), Decimal("0")),
            sum((line.credit_amount for line in entry.lines), Decimal("0")),
        )
        self.assertIn(f"/customers/{self.customer_id}/payments/{payment.id}/print", response.headers["Location"])
        receipt = self.client.get(response.headers["Location"])
        self.assertEqual(receipt.status_code, 200)
        self.assertIn(b"RCPT-", receipt.data)
        self.assertIn(b"INV-OLD", receipt.data)

    def test_payment_cannot_exceed_customer_balance(self):
        self.add_invoice("INV-ONLY", "100")

        response = self.client.post(
            f"/customers/{self.customer_id}/payments/new",
            data={"amount": "100.01", "destination": f"cashbox:{self.cashbox_id}"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("يتجاوز الرصيد المستحق".encode(), response.data)
        self.assertEqual(CustomerPayment.query.count(), 0)
        self.assertEqual(CustomerPaymentAllocation.query.count(), 0)
        self.assertEqual(TreasuryVoucher.query.count(), 0)

    def test_payment_cannot_exceed_open_invoice_balances(self):
        invoice = self.add_invoice("INV-PAID", "100")
        invoice.paid_amount = Decimal("40")
        db.session.commit()

        response = self.client.post(
            f"/customers/{self.customer_id}/payments/new",
            data={"amount": "61", "destination": f"cashbox:{self.cashbox_id}"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("مجموع أرصدة الفواتير المستحقة".encode(), response.data)
        self.assertEqual(CustomerPayment.query.count(), 0)
        self.assertEqual(invoice.paid_amount, Decimal("40"))

    def test_customer_receivables_account_is_created_when_missing(self):
        Account.query.filter_by(code="1201").delete()
        db.session.commit()
        self.add_invoice("INV-NO-RECEIVABLES", "100")

        response = self.client.post(
            f"/customers/{self.customer_id}/payments/new",
            data={
                "amount": "25",
                "destination": f"cashbox:{self.cashbox_id}",
                "payment_method": "cash",
            },
        )

        self.assertEqual(response.status_code, 302)
        receivables = Account.query.filter_by(code="1201").one()
        self.assertEqual(receivables.account_type, "asset")
        self.assertEqual(receivables.normal_balance, "debit")
        entry = JournalEntry.query.filter_by(
            source_type="treasury_voucher",
            source_id=CustomerPayment.query.one().treasury_voucher_id,
        ).one()
        self.assertIn(receivables.id, {line.account_id for line in entry.lines})


if __name__ == "__main__":
    unittest.main()
