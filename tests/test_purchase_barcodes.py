import unittest
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.modules.branches.models import Branch, Warehouse
from app.modules.inventory.models import StockBalance
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.purchases.models import (
    PurchaseInvoice,
    PurchaseInvoiceItem,
    PurchaseOrder,
    PurchaseOrderItem,
)
from app.modules.suppliers.models import Supplier
from app.modules.units.models import Unit
from app.modules.users.models import Permission, Role, User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False


class PurchaseBarcodePrintTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        permission = Permission(code="purchases.view", name="View purchases", is_active=True)
        products_permission = Permission(code="products.view", name="View products", is_active=True)
        role = Role(code="purchase-viewer", name="Purchase viewer", is_active=True)
        role.permissions.extend([permission, products_permission])
        user = User(username="barcode-viewer", full_name="Barcode Viewer", is_active=True)
        user.set_password("test-password")
        user.roles.append(role)

        branch = Branch(code="BR-BARCODE", name="Barcode branch", is_active=True)
        piece = Unit(code="PCS-BARCODE", name="قطعة", decimal_places=0, is_active=True)
        carton = Unit(code="CTN-BARCODE", name="كرتونة", decimal_places=0, is_active=True)
        supplier = Supplier(code="SUP-BARCODE", name="Barcode supplier", is_active=True)
        db.session.add_all([user, branch, piece, carton, supplier])
        db.session.flush()

        warehouse = Warehouse(
            code="WH-BARCODE",
            name="Barcode warehouse",
            branch_id=branch.id,
            is_active=True,
        )
        product = Product(
            code="PROD-BARCODE",
            name="Blanket",
            base_unit_id=piece.id,
            is_active=True,
        )
        db.session.add_all([warehouse, product])
        db.session.flush()
        db.session.add_all([
            ProductUnit(
                product_id=product.id,
                unit_id=piece.id,
                conversion_factor=Decimal("1"),
                is_base_unit=True,
                is_purchase_unit=False,
                is_sale_unit=True,
            ),
            ProductBarcode(
                product_id=product.id,
                unit_id=piece.id,
                barcode="1234567890128",
                is_primary=True,
                is_active=True,
            ),
            ProductUnit(
                product_id=product.id,
                unit_id=carton.id,
                conversion_factor=Decimal("10"),
                is_base_unit=False,
                is_purchase_unit=True,
                is_sale_unit=False,
            ),
            StockBalance(
                product_id=product.id,
                warehouse_id=warehouse.id,
                available_quantity=Decimal("12"),
            ),
        ])
        invoice = PurchaseInvoice(
            reference="PINV-BARCODE",
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            payment_type="credit",
            status="approved",
            total_amount=Decimal("500"),
            created_by_id=user.id,
        )
        db.session.add(invoice)
        db.session.flush()
        db.session.add(PurchaseInvoiceItem(
            purchase_invoice_id=invoice.id,
            product_id=product.id,
            unit_id=carton.id,
            quantity=Decimal("5"),
            received_quantity=Decimal("5"),
            unit_cost=Decimal("100"),
            discount_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            line_total=Decimal("500"),
        ))
        order = PurchaseOrder(
            reference="PO-BARCODE",
            supplier_id=supplier.id,
            warehouse_id=warehouse.id,
            status="approved",
            total_amount=Decimal("200"),
            created_by_id=user.id,
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(PurchaseOrderItem(
            purchase_order_id=order.id,
            product_id=product.id,
            unit_id=piece.id,
            quantity=Decimal("20"),
            received_quantity=Decimal("0"),
            unit_cost=Decimal("10"),
            discount_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            line_total=Decimal("200"),
        ))
        db.session.commit()

        self.invoice_id = invoice.id
        self.order_id = order.id
        self.product_id = product.id
        self.piece_unit_id = piece.id
        self.barcode_id = ProductBarcode.query.filter_by(product_id=product.id).one().id
        self.client = self.app.test_client()
        response = self.client.post(
            "/login",
            data={"username": "barcode-viewer", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_invoice_prints_one_base_unit_label_per_piece(self):
        response = self.client.get(
            f"/purchases/invoices/{self.invoice_id}/print-barcodes"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.count(b'class="print-label"'), 50)
        barcode = ProductBarcode.query.filter_by(
            product_id=self.product_id,
            unit_id=self.piece_unit_id,
        ).one()
        self.assertEqual(response.data.count(barcode.barcode.encode()), 100)
        self.assertIn(b"50" , response.data)
        self.assertIn(b"38" , response.data)
        self.assertIn(b"25" , response.data)

    def test_barcode_uses_the_available_sticker_space(self):
        response = self.client.get(
            f"/purchases/invoices/{self.invoice_id}/print-barcodes"
        )
        rendered = response.get_data(as_text=True)
        stylesheet_response = self.client.get(
            "/static/css/modules/purchases/print_barcodes.css"
        )
        stylesheet = stylesheet_response.get_data(as_text=True)
        stylesheet_response.close()
        script_response = self.client.get(
            "/static/js/modules/purchases/print_barcodes.js"
        )
        script = script_response.get_data(as_text=True)
        script_response.close()

        self.assertIn('data-sticker-width="50" data-sticker-height="25" data-barcode-width="46"', rendered)
        self.assertIn('data-sticker-width="38" data-sticker-height="25" data-barcode-width="34"', rendered)
        self.assertIn("@page { size: 50mm 25mm; margin: 0; }", rendered)
        self.assertNotIn("@page { size: A4", stylesheet)
        self.assertNotIn("@page", stylesheet)
        self.assertIn("break-after: page", stylesheet)
        self.assertIn("width: var(--barcode-width)", stylesheet)
        self.assertIn("height: var(--barcode-height)", stylesheet)
        self.assertIn("اضبط وسيط Xprinter حسب المقاس المحدد", rendered)
        self.assertNotIn('<img class="print-logo"', rendered)
        self.assertIn("--barcode-width: 46mm; --barcode-height: 16.283mm", stylesheet)
        self.assertIn("writing-mode: horizontal-tb", stylesheet)
        self.assertNotIn("transform:", stylesheet)
        self.assertIn("grid-template-rows: auto minmax(0, 1fr)", stylesheet)
        self.assertIn("gap: .5mm", stylesheet)
        self.assertIn("width: var(--sticker-width);", stylesheet)
        self.assertIn("height: var(--sticker-height);", stylesheet)
        self.assertIn("overflow: visible; writing-mode: horizontal-tb", stylesheet)
        self.assertNotIn("height: var(--sticker-height); min-width: 0", stylesheet)
        self.assertIn("pageSizeStyle.textContent = `@page { size: ${stickerWidth}mm ${stickerHeight}mm; margin: 0; }`", script)
        self.assertIn('setProperty("--barcode-width"', script)
        self.assertIn('setProperty("--sticker-width"', script)
        self.assertIn('setProperty("--sticker-height"', script)
        self.assertIn("barcodeWidth * 40 / 113", script)
        for sticker_width, barcode_width in ((50, 46), (38, 34)):
            self.assertLessEqual(barcode_width + 3, sticker_width)
            barcode_height = barcode_width * 40 / 113
            content_height = 2.822 * 1.1 + barcode_height + 0.5 + 2.469 + 1.6
            self.assertLessEqual(content_height, 25)

    def test_individual_product_barcode_uses_same_size_selector_and_page(self):
        response = self.client.get(f"/products/barcodes/{self.barcode_id}/print")

        self.assertEqual(response.status_code, 200)
        rendered = response.get_data(as_text=True)
        stylesheet_response = self.client.get(
            "/static/css/modules/purchases/print_barcodes.css"
        )
        stylesheet = stylesheet_response.get_data(as_text=True)
        stylesheet_response.close()
        self.assertIn("@page { size: 50mm 25mm; margin: 0; }", rendered)
        self.assertIn('data-sticker-width="50" data-sticker-height="25" data-barcode-width="46"', rendered)
        self.assertIn('data-sticker-width="38" data-sticker-height="25" data-barcode-width="34"', rendered)
        self.assertIn("js/modules/purchases/print_barcodes.js", rendered)
        self.assertIn('viewBox="0 0 113 40"', rendered)

    def test_product_list_prints_one_or_all_available_base_unit_labels(self):
        one_response = self.client.get(
            f"/products/{self.product_id}/print-barcodes?quantity=one"
        )
        all_response = self.client.get(
            f"/products/{self.product_id}/print-barcodes?quantity=available"
        )

        self.assertEqual(one_response.status_code, 200)
        self.assertEqual(one_response.data.count(b'class="print-label"'), 1)
        self.assertEqual(all_response.status_code, 200)
        self.assertEqual(all_response.data.count(b'class="print-label"'), 12)

    def test_product_list_shows_barcode_actions_and_quantity_choice(self):
        response = self.client.get("/products")

        self.assertEqual(response.status_code, 200)
        self.assertIn("طباعة الباركود".encode(), response.data)
        self.assertIn("طباعة الكمية المتاحة كاملة".encode(), response.data)
        self.assertIn("طباعة باركود واحد".encode(), response.data)
        self.assertIn(b'data-available-quantity=', response.data)

    def test_fractional_available_quantity_cannot_be_printed_as_all_labels(self):
        stock = StockBalance.query.filter_by(product_id=self.product_id).one()
        stock.available_quantity = Decimal("12.5")
        db.session.commit()

        response = self.client.get(
            f"/products/{self.product_id}/print-barcodes?quantity=available"
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/products")

    def test_order_prints_one_label_for_each_ordered_piece(self):
        response = self.client.get(
            f"/purchases/orders/{self.order_id}/print-barcodes"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("20".encode(), response.data)
        self.assertEqual(response.data.count(b'class="print-label"'), 20)


if __name__ == "__main__":
    unittest.main()