import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.branches.models import Branch, Warehouse
from app.modules.customers.models import Customer
from app.modules.inventory.models import StockBalance
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.treasury.models import Cashbox
from app.modules.units.models import Unit
from app.modules.users.models import Permission, Role, User
from app.modules.sales.models import SalesInvoice
from app.modules.accounting.models import JournalEntry
from app.modules.accounting.models import Account


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class SalesInvoiceCreationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        permissions = [
            Permission(code="sales.create", name="Create sales", is_active=True),
            Permission(code="sales.view", name="View sales", is_active=True),
            Permission(code="accounting.view", name="View accounting", is_active=True),
            Permission(code="sales.approve", name="Approve sales", is_active=True),
        ]
        role = Role(code="sales-admin", name="Sales admin", is_active=True, permissions=permissions)
        user = User(username="sales-admin", full_name="Sales Admin", is_active=True, roles=[role])
        user.set_password("test-password")
        system_admin_role = Role(code="admin", name="System admin", is_active=True)
        system_admin = User(
            username="system-admin",
            full_name="System Admin",
            is_active=True,
            roles=[system_admin_role],
        )
        system_admin.set_password("test-password")
        branch = Branch(code="BR-SALES", name="Sales branch", is_active=True)
        unit = Unit(code="PCS-SALES", name="Piece", decimal_places=0, is_active=True)
        customer = Customer(
            code="CUS-SALES",
            name="Sales customer",
            customer_type="individual",
            is_active=True,
        )
        cashbox = Cashbox(code="CASH-SALES", name="Sales cashbox", is_active=True)
        db.session.add_all([user, system_admin, branch, unit, customer, cashbox])
        db.session.flush()

        warehouse = Warehouse(
            code="WH-SALES",
            name="Sales warehouse",
            branch_id=branch.id,
            is_active=True,
        )
        product = Product(
            code="PROD-SALES",
            name="Sales product",
            base_unit_id=unit.id,
            cost_price=Decimal("20"),
            sale_price=Decimal("30.5"),
            is_active=True,
        )
        db.session.add_all([warehouse, product])
        db.session.flush()
        db.session.add_all([
            ProductUnit(
                product_id=product.id,
                unit_id=unit.id,
                conversion_factor=Decimal("1"),
                is_base_unit=True,
                is_purchase_unit=True,
                is_sale_unit=True,
            ),
            StockBalance(
                product_id=product.id,
                warehouse_id=warehouse.id,
                available_quantity=Decimal("10"),
            ),
        ])
        barcode = ProductBarcode(
            product_id=product.id,
            unit_id=unit.id,
            barcode="1234567890123",
            is_primary=True,
            is_active=True,
        )
        db.session.add(barcode)
        db.session.commit()

        self.customer_id = customer.id
        self.warehouse_id = warehouse.id
        self.product_id = product.id
        self.unit_id = unit.id
        self.barcode = barcode.barcode
        self.cashbox_id = cashbox.id
        self.client = self.app.test_client()
        self.system_admin_client = self.app.test_client()
        response = self.client.post(
            "/login",
            data={"username": "sales-admin", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)
        response = self.system_admin_client.post(
            "/login",
            data={"username": "system-admin", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def invoice_data(self, payment_type, **payment_fields):
        return {
            "customer_id": str(self.customer_id),
            "warehouse_id": str(self.warehouse_id),
            "payment_type": payment_type,
            "product_ids": str(self.product_id),
            "unit_ids": str(self.unit_id),
            "quantities": "2",
            "unit_prices": "30",
            "discounts": "0",
            "taxes": "0",
            **payment_fields,
        }

    def test_credit_invoice_ignores_payment_fields_and_calculates_profit(self):
        response = self.client.post(
            "/sales/invoices/new",
            data=self.invoice_data(
                "credit",
                paid_amount="60",
                destination="invalid:999",
                payment_method="cash",
            ),
        )

        self.assertEqual(response.status_code, 302)
        invoice = SalesInvoice.query.one()
        self.assertEqual(invoice.total_amount, Decimal("60.0000"))
        self.assertEqual(invoice.paid_amount, Decimal("0.0000"))
        self.assertEqual(invoice.cost_total, Decimal("40.0000"))
        self.assertEqual(invoice.gross_profit, Decimal("20.0000"))
        self.assertEqual(invoice.items[0].cost_total, Decimal("40.0000"))

        detail = self.client.get(f"/sales/invoices/{invoice.id}")
        printed = self.client.get(f"/sales/invoices/{invoice.id}/print")
        self.assertIn("20", detail.get_data(as_text=True))
        self.assertNotIn("نسبة هامش الربح", detail.get_data(as_text=True))
        self.assertNotIn("تكلفة البضاعة", detail.get_data(as_text=True))
        self.assertNotIn("نسبة هامش الربح", printed.get_data(as_text=True))
        self.assertNotIn("تكلفة البضاعة", printed.get_data(as_text=True))

    def test_cash_invoice_uses_the_full_invoice_total_as_paid_amount(self):
        response = self.client.post(
            "/sales/invoices/new",
            data=self.invoice_data(
                "cash",
                destination=f"cashbox:{self.cashbox_id}",
                payment_method="cash",
            ),
        )

        self.assertEqual(response.status_code, 302)
        invoice = SalesInvoice.query.one()
        self.assertEqual(invoice.total_amount, Decimal("60.0000"))
        self.assertEqual(invoice.paid_amount, Decimal("60.0000"))
        self.assertEqual(invoice.cashbox_id, self.cashbox_id)

    def test_accounting_pages_include_guide_tab_and_guide_content(self):
        accounting_paths = (
            "/accounting/accounts",
            "/accounting/journal",
            "/accounting/ledger",
            "/accounting/trial-balance",
            "/accounting/guide",
        )
        for path in accounting_paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                rendered = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn("الدليل", rendered)

        guide = self.client.get("/accounting/guide")
        rendered = guide.get_data(as_text=True)
        self.assertIn("دليل المحاسبة", rendered)
        self.assertIn("الربط التلقائي بالحركات", rendered)
        self.assertIn("شجرة الحسابات", rendered)
        self.assertIn("ميزان المراجعة", rendered)

    def test_dashboard_shows_gross_profit_before_expenses(self):
        response = self.client.post("/sales/invoices/new", data=self.invoice_data("credit"))
        self.assertEqual(response.status_code, 302)
        invoice = SalesInvoice.query.one()
        invoice.status = "approved"
        db.session.commit()

        dashboard = self.client.get("/dashboard")
        rendered = dashboard.get_data(as_text=True)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("الربح قبل المصاريف", rendered)
        self.assertIn("<strong class=\"stat-value\">20</strong>", rendered)

    def test_sales_approval_creates_revenue_customer_and_cogs_entries(self):
        response = self.client.post("/sales/invoices/new", data=self.invoice_data("credit"))
        self.assertEqual(response.status_code, 302)
        invoice = SalesInvoice.query.one()

        approval = self.client.post(f"/sales/invoices/{invoice.id}/approve")
        self.assertEqual(approval.status_code, 302)

        revenue_entry = JournalEntry.query.filter_by(
            source_type="sales_invoice",
            source_id=invoice.id,
        ).one()
        cogs_entry = JournalEntry.query.filter_by(
            source_type="sales_invoice_cogs",
            source_id=invoice.id,
        ).one()
        self.assertEqual(revenue_entry.status, "approved")
        self.assertEqual(cogs_entry.status, "approved")
        self.assertEqual(
            sum((line.debit_amount for line in revenue_entry.lines), Decimal("0")),
            sum((line.credit_amount for line in revenue_entry.lines), Decimal("0")),
        )
        self.assertEqual(
            sum((line.debit_amount for line in cogs_entry.lines), Decimal("0")),
            sum((line.credit_amount for line in cogs_entry.lines), Decimal("0")),
        )

    def test_partial_invoice_keeps_user_entered_payment_amount(self):
        response = self.client.post(
            "/sales/invoices/new",
            data=self.invoice_data(
                "partial",
                paid_amount="15",
                destination=f"cashbox:{self.cashbox_id}",
                payment_method="cash",
            ),
        )

        self.assertEqual(response.status_code, 302)
        invoice = SalesInvoice.query.one()
        self.assertEqual(invoice.paid_amount, Decimal("15.0000"))

    def test_default_chart_and_treasury_links_are_created_automatically(self):
        response = self.client.get("/sales/invoices/new")
        self.assertEqual(response.status_code, 200)

        expected_codes = {
            "1000", "1010", "1101", "1201", "1301", "2000", "2101",
            "2102", "3000", "3001", "4000", "4001", "4002", "5000",
            "5001", "5100",
        }
        existing_codes = {account.code for account in Account.query.all()}
        self.assertTrue(expected_codes.issubset(existing_codes))

        cashbox = db.session.get(Cashbox, self.cashbox_id)
        self.assertIsNotNone(cashbox.account_id)
        self.assertTrue(db.session.get(Account, cashbox.account_id).is_active)

    def test_profit_preview_is_admin_only_and_cost_is_not_exposed_in_search_for_sales_users(self):
        sales_user_form = self.client.get("/sales/invoices/new").get_data(as_text=True)
        admin_form = self.system_admin_client.get("/sales/invoices/new").get_data(as_text=True)
        self.assertNotIn("ملخص الربحية", sales_user_form)
        self.assertIn("ملخص الربحية", admin_form)

        sales_user_products = self.client.get("/sales/invoices/products-search?q=Sales").get_json()
        admin_products = self.system_admin_client.get("/sales/invoices/products-search?q=Sales").get_json()
        self.assertNotIn("unit_cost", sales_user_products["products"][0]["units"][0])
        self.assertEqual(sales_user_products["products"][0]["units"][0]["sale_price"], "31")
        self.assertEqual(admin_products["products"][0]["units"][0]["unit_cost"], "20")
        sales_user_barcode = self.client.get(
            f"/sales/invoices/product-by-barcode?barcode={self.barcode}"
        ).get_json()
        admin_barcode = self.system_admin_client.get(
            f"/sales/invoices/product-by-barcode?barcode={self.barcode}"
        ).get_json()
        self.assertNotIn("unit_cost", sales_user_barcode)
        self.assertEqual(sales_user_barcode["sale_price"], "31")
        self.assertEqual(admin_barcode["unit_cost"], "20")

    def test_fractional_invoice_inputs_are_rejected(self):
        cases = [
            ("quantities", "credit"),
            ("unit_prices", "credit"),
            ("discounts", "credit"),
            ("taxes", "credit"),
            ("discount_amount", "credit"),
            ("tax_amount", "credit"),
            ("paid_amount", "partial"),
        ]
        for field, payment_type in cases:
            with self.subTest(field=field):
                data = self.invoice_data(payment_type, **{field: "1.5"})
                if payment_type == "partial":
                    data.update({
                        "destination": f"cashbox:{self.cashbox_id}",
                        "payment_method": "cash",
                    })
                response = self.client.post("/sales/invoices/new", data=data)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(SalesInvoice.query.count(), 0)

    def test_invoice_views_round_existing_fractional_values_to_whole_numbers(self):
        self.client.post("/sales/invoices/new", data=self.invoice_data("credit"))
        invoice = SalesInvoice.query.one()
        invoice.subtotal = Decimal("60.5")
        invoice.total_amount = Decimal("60.5")
        invoice.items[0].quantity = Decimal("2.5")
        invoice.items[0].unit_price = Decimal("30.5")
        invoice.items[0].line_total = Decimal("76.25")
        db.session.commit()

        pages = [
            self.client.get(f"/sales/invoices/{invoice.id}"),
            self.client.get(f"/sales/invoices/{invoice.id}/print"),
            self.client.get("/sales/invoices"),
        ]
        detail, printed, listing = (page.get_data(as_text=True) for page in pages)
        self.assertIn("<strong>61</strong>", detail)
        self.assertIn("<strong>61</strong>", printed)
        self.assertIn("<td>3</td>", detail)
        self.assertIn("<td>31</td>", detail)
        self.assertIn('<td class="item-total">76</td>', printed)
        self.assertIn("<td>61</td>", listing)


if __name__ == "__main__":
    unittest.main()
