import unittest

from app import create_app
from app.extensions import db
from app.modules.branches.models import Branch, Warehouse
from app.modules.products.barcode_service import bars_for_text
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.suppliers.models import Supplier
from app.modules.units.models import Unit
from app.modules.users.models import Permission, Role, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class PurchaseBarcodeTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.branch = Branch(code="BR-1", name="Main branch")
        db.session.add(self.branch)
        db.session.flush()
        self.warehouse = Warehouse(
            branch_id=self.branch.id,
            code="WH-1",
            name="Main warehouse",
        )
        self.supplier = Supplier(code="SUP-1", name="Main supplier")
        self.unit = Unit(
            code="PCS",
            name="Piece",
            symbol="pc",
            decimal_places=0,
            is_active=True,
        )
        permission = Permission(
            code="purchases.create",
            name="Create purchases",
            is_active=True,
        )
        role = Role(code="purchase-admin", name="Purchase administrator", is_active=True)
        role.permissions.append(permission)
        self.user = User(
            username="purchase-user",
            full_name="Purchase User",
            is_active=True,
            roles=[role],
        )
        self.user.set_password("test-password")
        db.session.add_all([self.warehouse, self.supplier, self.unit, role, self.user])
        db.session.commit()
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = self.user.id

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def invoice_data(self, barcode="", product_id="", product_name="New product"):
        return {
            "supplier_id": str(self.supplier.id),
            "warehouse_id": str(self.warehouse.id),
            "payment_type": "credit",
            "paid_amount": "0",
            "discount_amount": "0",
            "extra_expenses": "0",
            "tax_amount": "0",
            "product_ids": [str(product_id)],
            "product_names": [product_name],
            "product_barcodes": [barcode],
            "unit_ids": [""],
            "unit_codes": ["PCS"],
            "carton_piece_counts": ["0"],
            "quantities": ["2"],
            "unit_costs": ["5"],
            "sale_prices": ["0"],
            "minimum_stocks": ["0"],
        }

    def create_invoice(self, data):
        return self.client.post("/purchases/invoices/new", data=data)

    def test_blank_barcode_keeps_automatic_ean13_generation(self):
        response = self.create_invoice(self.invoice_data())

        self.assertEqual(response.status_code, 302)
        product = Product.query.filter_by(name="New product").one()
        barcode = ProductBarcode.query.filter_by(product_id=product.id).one()
        self.assertEqual(len(barcode.barcode), 13)
        self.assertEqual(len(bars_for_text(barcode.barcode)), 95)

    def test_scanned_barcode_is_saved_for_new_product(self):
        barcode_value = "4006381333931"
        response = self.create_invoice(self.invoice_data(barcode=barcode_value))

        self.assertEqual(response.status_code, 302)
        product = Product.query.filter_by(name="New product").one()
        barcode = ProductBarcode.query.filter_by(product_id=product.id).one()
        self.assertEqual(barcode.barcode, barcode_value)
        self.assertTrue(barcode.is_primary)
        self.assertEqual(len(bars_for_text(barcode.barcode)), 95)

    def test_scanned_barcode_can_be_added_to_existing_product(self):
        product = Product(
            code="EXISTING-1",
            name="Existing product",
            base_unit_id=self.unit.id,
            cost_price=0,
            sale_price=0,
            minimum_stock=0,
            is_active=True,
        )
        db.session.add(product)
        db.session.flush()
        db.session.add(ProductUnit(
            product_id=product.id,
            unit_id=self.unit.id,
            conversion_factor=1,
            is_base_unit=True,
            is_purchase_unit=True,
            is_sale_unit=True,
        ))
        db.session.commit()

        response = self.create_invoice(self.invoice_data(
            barcode="4006381333931",
            product_id=product.id,
            product_name=product.name,
        ))

        self.assertEqual(response.status_code, 302)
        barcode = ProductBarcode.query.filter_by(product_id=product.id).one()
        self.assertEqual(barcode.barcode, "4006381333931")

    def test_duplicate_barcode_is_rejected(self):
        existing_product = Product(
            code="EXISTING-2",
            name="Other product",
            base_unit_id=self.unit.id,
            cost_price=0,
            sale_price=0,
            minimum_stock=0,
            is_active=True,
        )
        db.session.add(existing_product)
        db.session.flush()
        db.session.add(ProductBarcode(
            product_id=existing_product.id,
            unit_id=self.unit.id,
            barcode="4006381333931",
            is_primary=True,
            is_active=True,
        ))
        db.session.commit()

        response = self.create_invoice(self.invoice_data(barcode="4006381333931"))

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Product.query.filter_by(name="New product").first())
        self.assertEqual(ProductBarcode.query.count(), 1)
        self.assertIn("باركود الصنف مستخدم بالفعل", response.get_data(as_text=True))

    def test_invalid_barcode_is_rejected(self):
        response = self.create_invoice(self.invoice_data(barcode="12345"))

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(Product.query.filter_by(name="New product").first())
        self.assertIn("13 رقمًا", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
