import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account
from app.modules.branches.models import Branch
from app.modules.treasury.models import (
    BankAccount,
    Cashbox,
    TreasuryTransfer,
    TreasuryVoucher,
    WalletAccount,
)
from app.modules.treasury.services import TreasuryService
from app.modules.users.models import Permission, Role, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class TreasuryAccountDetailsTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        permissions = [
            Permission(code="treasury.view", name="View treasury", is_active=True),
            Permission(code="treasury.manage", name="Manage treasury", is_active=True),
        ]
        role = Role(code="admin", name="Admin", is_active=True, permissions=permissions)
        user = User(username="treasury-admin", full_name="Treasury Admin", is_active=True, roles=[role])
        user.set_password("test-password")
        branch = Branch(code="BR-001", name="Main branch", is_active=True)
        account = Account(
            code="CASH-MAIN",
            name="Main cash",
            account_type="asset",
            normal_balance="debit",
            is_active=True,
        )
        db.session.add_all([user, branch, account])
        db.session.commit()

        self.user_id = user.id
        self.branch_id = branch.id
        self.account_id = account.id
        self.client = self.app.test_client()
        response = self.client.post(
            "/login",
            data={"username": "treasury-admin", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_create_cashbox_with_automatic_code_and_branch(self):
        response = self.client.post(
            "/treasury/cashboxes",
            data={
                "code": "MANUAL-CODE",
                "name": "Main cashbox",
                "branch_id": str(self.branch_id),
                "custodian_id": "1",
                "opening_balance": "125.50",
                "opening_balance_date": "2026-12-01",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        cashbox = Cashbox.query.one()
        self.assertRegex(cashbox.code, r"^CASH-[A-F0-9]{12}$")
        self.assertNotEqual(cashbox.code, "MANUAL-CODE")
        self.assertEqual(cashbox.branch_id, self.branch_id)
        self.assertIsNone(cashbox.custodian_id)
        cashbox_account = Account.query.filter_by(code=f"CASH-{cashbox.code}").one()
        self.assertEqual(cashbox.account_id, cashbox_account.id)
        self.assertEqual(str(cashbox.opening_balance), "125.5000")
        self.assertEqual(cashbox.opening_balance_date.isoformat(), "2026-12-01")
        self.assertTrue(cashbox.is_active)
        self.assertIn(b"Main branch", response.data)
        self.assertNotIn("أمين الخزينة".encode(), response.data)

    def test_vouchers_are_read_only_in_treasury_management(self):
        response = self.client.get("/treasury/vouchers")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("إنشاء سند".encode(), response.data)
        self.assertNotIn(b'name="destination"', response.data)
        self.assertEqual(self.client.post("/treasury/vouchers").status_code, 405)

    def test_transfer_reference_is_generated_automatically(self):
        source = Cashbox(code="SOURCE", name="Source", account_id=self.account_id, is_active=True)
        destination_account = Account(
            code="BANK-TARGET",
            name="Destination bank",
            account_type="asset",
            normal_balance="debit",
            is_active=True,
        )
        db.session.add(destination_account)
        db.session.flush()
        destination = BankAccount(
            code="TARGET",
            name="Target",
            account_id=destination_account.id,
            is_active=True,
        )
        db.session.add_all([source, destination])
        db.session.commit()

        response = self.client.post(
            "/treasury/transfers",
            data={
                "reference": "MANUAL-REFERENCE",
                "from_destination": f"cashbox:{source.id}",
                "to_destination": f"bank:{destination.id}",
                "amount": "10",
            },
        )

        self.assertEqual(response.status_code, 200)
        transfer = TreasuryTransfer.query.one()
        self.assertRegex(transfer.reference, r"^TRF-[A-F0-9]{12}$")
        self.assertNotEqual(transfer.reference, "MANUAL-REFERENCE")

    def test_available_balances_include_vouchers_and_transfers(self):
        cashbox = Cashbox(
            code="BAL-CASH",
            name="Balance cashbox",
            opening_balance="100",
            account_id=self.account_id,
            is_active=True,
        )
        bank = BankAccount(
            code="BAL-BANK",
            name="Balance bank",
            opening_balance="200",
            account_id=self.account_id,
            is_active=True,
        )
        wallet = WalletAccount(
            code="BAL-WALLET",
            name="Balance wallet",
            opening_balance="300",
            account_id=self.account_id,
            is_active=True,
        )
        db.session.add_all([cashbox, bank, wallet])
        db.session.flush()
        db.session.add_all([
            TreasuryVoucher(
                reference="BAL-RECEIPT-CASH",
                voucher_type="receipt",
                cashbox_id=cashbox.id,
                amount="50",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryVoucher(
                reference="BAL-PAYMENT-CASH",
                voucher_type="payment",
                cashbox_id=cashbox.id,
                amount="10",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryVoucher(
                reference="BAL-RECEIPT-BANK",
                voucher_type="receipt",
                bank_account_id=bank.id,
                amount="20",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryVoucher(
                reference="BAL-PAYMENT-WALLET",
                voucher_type="payment",
                wallet_account_id=wallet.id,
                amount="5",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryTransfer(
                reference="BAL-TRANSFER-1",
                from_type="cashbox",
                from_id=cashbox.id,
                to_type="bank",
                to_id=bank.id,
                amount="25",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryTransfer(
                reference="BAL-TRANSFER-2",
                from_type="wallet",
                from_id=wallet.id,
                to_type="cashbox",
                to_id=cashbox.id,
                amount="8",
                status="approved",
                created_by_id=self.user_id,
            ),
        ])
        db.session.commit()

        self.assertEqual(
            TreasuryService.destination_balances("cashbox", [cashbox])[cashbox.id],
            Decimal("123"),
        )
        self.assertEqual(
            TreasuryService.destination_balances("bank", [bank])[bank.id],
            Decimal("245"),
        )
        self.assertEqual(
            TreasuryService.destination_balances("wallet", [wallet])[wallet.id],
            Decimal("287"),
        )

    def test_treasury_dashboard_summarizes_balances_receipts_payments_and_transfers(self):
        cashbox = Cashbox(
            code="DASH-CASH",
            name="Dashboard cashbox",
            opening_balance="100",
            account_id=self.account_id,
            is_active=True,
        )
        bank = BankAccount(
            code="DASH-BANK",
            name="Dashboard bank",
            opening_balance="200",
            account_id=self.account_id,
            is_active=True,
        )
        db.session.add_all([cashbox, bank])
        db.session.flush()
        db.session.add_all([
            TreasuryVoucher(
                reference="DASH-RECEIPT",
                voucher_type="receipt",
                cashbox_id=cashbox.id,
                amount="50",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryVoucher(
                reference="DASH-PAYMENT",
                voucher_type="payment",
                bank_account_id=bank.id,
                amount="20",
                status="approved",
                created_by_id=self.user_id,
            ),
            TreasuryTransfer(
                reference="DASH-TRANSFER",
                from_type="cashbox",
                from_id=cashbox.id,
                to_type="bank",
                to_id=bank.id,
                amount="15",
                status="approved",
                created_by_id=self.user_id,
            ),
        ])
        db.session.commit()

        response = self.client.get("/treasury/?date_from=2020-01-01&date_to=2099-12-31")

        self.assertEqual(response.status_code, 200)
        self.assertIn("إجمالي الرصيد الحالي".encode(), response.data)
        self.assertIn("إجمالي المبالغ الداخلة".encode(), response.data)
        self.assertIn("إجمالي المبالغ الخارجة".encode(), response.data)
        self.assertIn("Dashboard cashbox".encode(), response.data)
        self.assertIn("Dashboard bank".encode(), response.data)
        self.assertIn(b'treasury-inflow-cell">50 ', response.data)
        self.assertIn(b'treasury-outflow-cell">20 ', response.data)
        self.assertIn(b"15 ", response.data)

    def test_create_bank_account_with_automatic_code_and_minimal_details(self):
        response = self.client.post(
            "/treasury/banks",
            data={
                "code": "MANUAL-CODE",
                "name": "Operating account",
                "bank_name": "Example Bank",
                "bank_branch": "Downtown",
                "account_holder": "RemovedHolderXYZ",
                "account_number": "123456789012",
                "iban": "EG123456789012345678901234567890",
                "branch_id": str(self.branch_id),
                "account_id": str(self.account_id),
                "opening_balance": "500",
                "opening_balance_date": "2026-12-02",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        bank = BankAccount.query.one()
        self.assertRegex(bank.code, r"^BNK-[A-F0-9]{12}$")
        self.assertNotEqual(bank.code, "MANUAL-CODE")
        self.assertIsNone(bank.bank_branch)
        self.assertIsNone(bank.account_holder)
        self.assertIsNone(bank.account_number)
        self.assertIsNone(bank.iban)
        self.assertIsNone(bank.branch_id)
        bank_account = Account.query.filter_by(code=f"BANK-{bank.code}").one()
        self.assertEqual(bank.account_id, bank_account.id)
        self.assertNotEqual(bank.account_id, self.account_id)
        self.assertEqual(bank.opening_balance_date.isoformat(), "2026-12-02")
        self.assertTrue(bank.is_active)
        self.assertIn(bank.code.encode(), response.data)
        self.assertNotIn(b"123456789012", response.data)
        self.assertNotIn(b"EG123456789012345678901234567890", response.data)
        self.assertNotIn(b"Downtown", response.data)
        self.assertNotIn(b"RemovedHolderXYZ", response.data)
        self.assertNotIn("فرع النظام".encode(), response.data)

    def test_create_wallet_generates_code_and_links_account_without_holder_or_branch(self):
        response = self.client.post(
            "/treasury/wallets",
            data={
                "code": "MANUAL-WALLET",
                "name": "Branch wallet",
                "provider": "Vodafone Cash",
                "wallet_number": "01012345678",
                "account_holder": "RemovedWalletHolder",
                "branch_id": str(self.branch_id),
                "opening_balance": "25",
                "opening_balance_date": "2026-12-03",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        from app.modules.treasury.models import WalletAccount
        wallet = WalletAccount.query.one()
        self.assertRegex(wallet.code, r"^WAL-[A-F0-9]{12}$")
        self.assertNotEqual(wallet.code, "MANUAL-WALLET")
        self.assertIsNone(wallet.account_holder)
        self.assertIsNone(wallet.branch_id)
        wallet_account = Account.query.filter_by(code=f"WALLET-{wallet.code}").one()
        self.assertEqual(wallet.account_id, wallet_account.id)
        self.assertEqual(wallet.provider, "Vodafone Cash")
        self.assertIn(wallet.code.encode(), response.data)
        self.assertIn(b"5678", response.data)
        self.assertNotIn(b"01012345678", response.data)
        self.assertNotIn(b"RemovedWalletHolder", response.data)
        self.assertNotIn("فرع النظام".encode(), response.data)


if __name__ == "__main__":
    unittest.main()
