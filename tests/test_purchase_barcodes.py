import unittest
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from app import create_app
from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.branches.models import Branch, Warehouse
from app.modules.inventory.models import StockBalance
from app.modules.inventory.services import InventoryService
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.purchases.models import (
    PurchaseInvoice,
    PurchaseInvoiceItem,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchasePriceHistory,
)
from app.modules.purchases.services import PurchaseService
from app.modules.suppliers.models import Supplier, SupplierTransaction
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
        create_permission = Permission(code="purchases.create", name="Create purchases", is_active=True)
        approve_permission = Permission(code="purchases.approve", name="Approve purchases", is_active=True)
        products_permission = Permission(code="products.view", name="View products", is_active=True)
        role = Role(code="purchase-viewer", name="Purchase viewer", is_active=True)
        role.permissions.extend([permission, create_permission, approve_permission, products_permission])
        user = User(username="barcode-viewer", full_name="Barcode Viewer", is_active=True)
        user.set_password("test-password")
        user.roles.append(role)

        branch = Branch(code="BR-BARCODE", name="Barcode branch", is_active=True)
        piece = Unit(code="PCS", name="قطعة", decimal_places=0, is_active=True)
        carton = Unit(code="CTN", name="كرتونة", decimal_places=0, is_active=True)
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
        draft_product = Product(
            code="PROD-DRAFT",
            name="Draft-only product",
            base_unit_id=piece.id,
            is_active=True,
            is_published=False,
        )
        db.session.add_all([warehouse, product, draft_product])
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
            ProductUnit(
                product_id=draft_product.id,
                unit_id=piece.id,
                conversion_factor=Decimal("1"),
                is_base_unit=True,
                is_purchase_unit=True,
                is_sale_unit=True,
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
        self.draft_product_id = draft_product.id
        self.supplier_id = supplier.id
        self.warehouse_id = warehouse.id
        self.piece_unit_id = piece.id
        self.carton_unit_id = carton.id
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

    def test_invoice_displays_cost_per_base_unit(self):
        item = PurchaseInvoiceItem.query.filter_by(
            purchase_invoice_id=self.invoice_id
        ).one()

        self.assertEqual(item.base_unit_cost, Decimal("10"))
        self.assertEqual(item.line_total, Decimal("500"))
        detail_response = self.client.get(f"/purchases/invoices/{self.invoice_id}")
        print_response = self.client.get(f"/purchases/invoices/{self.invoice_id}/print")

        self.assertIn("تكلفة القطعة".encode(), detail_response.data)
        self.assertIn(b">10</td>", detail_response.data)
        self.assertIn("تكلفة القطعة".encode(), print_response.data)
        self.assertIn(b">10</td>", print_response.data)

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

        self.assertIn('data-sticker-width="50" data-sticker-height="25" data-barcode-width="42"', rendered)
        self.assertIn('data-sticker-width="38" data-sticker-height="25" data-barcode-width="31"', rendered)
        self.assertIn("@page { size: 50mm 25mm; margin: 0; }", rendered)
        self.assertNotIn("@page { size: A4", stylesheet)
        self.assertNotIn("@page", stylesheet)
        self.assertIn("break-after: page", stylesheet)
        self.assertIn("width: var(--barcode-width)", stylesheet)
        self.assertIn("height: var(--barcode-height)", stylesheet)
        self.assertIn("اختر الاتجاه أفقي (Landscape)", rendered)
        self.assertNotIn('<img class="print-logo"', rendered)
        self.assertIn("--barcode-width: 42mm; --barcode-height: 14.867mm", stylesheet)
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
        for sticker_width, barcode_width in ((50, 42), (38, 31)):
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
        self.assertIn('data-sticker-width="50" data-sticker-height="25" data-barcode-width="42"', rendered)
        self.assertIn('data-sticker-width="38" data-sticker-height="25" data-barcode-width="31"', rendered)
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

    def test_purchase_product_search_accepts_product_code_and_barcode(self):
        for search_value in ("PROD-BARCODE", "1234567890128"):
            with self.subTest(search_value=search_value):
                response = self.client.get(
                    "/purchases/products/search",
                    query_string={"q": search_value},
                )

                self.assertEqual(response.status_code, 200)
                product = response.get_json()["products"][0]
                self.assertEqual(product["id"], self.product_id)
                self.assertEqual(product["code"], "PROD-BARCODE")

    def test_fractional_available_quantity_cannot_be_printed_as_all_labels(self):
        stock = StockBalance.query.filter_by(product_id=self.product_id).one()
        stock.available_quantity = Decimal("12.5")
        db.session.commit()
        response = self.client.get(
            f"/products/{self.product_id}/print-barcodes?quantity=available"
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/products")

    def create_draft_invoice(self):
        invoice = PurchaseInvoice(
            reference=f"PINV-DRAFT-{uuid4().hex[:8]}",
            supplier_id=self.supplier_id,
            warehouse_id=self.warehouse_id,
            payment_type="credit",
            status="draft",
            subtotal=Decimal("20"),
            total_amount=Decimal("20"),
            created_by_id=User.query.filter_by(username="barcode-viewer").one().id,
        )
        db.session.add(invoice)
        db.session.flush()
        db.session.add(PurchaseInvoiceItem(
            purchase_invoice_id=invoice.id,
            product_id=self.draft_product_id,
            unit_id=self.piece_unit_id,
            quantity=Decimal("2"),
            unit_cost=Decimal("10"),
            discount_amount=Decimal("0"),
            tax_amount=Decimal("0"),
            line_total=Decimal("20"),
            sale_price=Decimal("25"),
            minimum_stock=Decimal("7"),
        ))
        db.session.commit()
        return invoice

    def test_draft_invoice_can_be_edited_and_deleted(self):
        invoice = self.create_draft_invoice()

        edit_response = self.client.get(f"/purchases/invoices/{invoice.id}/edit")
        self.assertEqual(edit_response.status_code, 200)
        self.assertIn("تعديل فاتورة شراء".encode(), edit_response.data)
        self.assertIn(b"Draft-only product", edit_response.data)

        response = self.client.post(
            f"/purchases/invoices/{invoice.id}/edit",
            data={
                "supplier_id": str(self.supplier_id),
                "warehouse_id": str(self.warehouse_id),
                "purchase_order_id": "",
                "payment_type": "credit",
                "paid_amount": "0",
                "discount_amount": "0",
                "extra_expenses": "0",
                "tax_amount": "0",
                "product_ids": [str(self.draft_product_id)],
                "product_names": ["Draft-only product"],
                "unit_ids": [str(self.piece_unit_id)],
                "unit_codes": ["PCS"],
                "carton_piece_counts": [""],
                "quantities": ["3"],
                "unit_costs": ["12"],
                "sale_prices": ["0"],
                "minimum_stocks": ["0"],
            },
        )
        self.assertEqual(
            response.status_code,
            302,
            response.get_data(as_text=True).split('class="notice error">')[-1].split("</div>")[0],
        )
        self.assertEqual(len(invoice.items), 1)
        self.assertEqual(invoice.items[0].quantity, Decimal("3"))
        self.assertEqual(invoice.total_amount, Decimal("36"))

        response = self.client.post(f"/purchases/invoices/{invoice.id}/delete")
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(db.session.get(PurchaseInvoice, invoice.id))

    def test_draft_products_are_published_only_on_invoice_approval(self):
        invoice = self.create_draft_invoice()

        response = self.client.get("/products")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Draft-only product", response.data)

        with patch.object(PurchaseService, "_receive_invoice_items", return_value=1), patch.object(
            PurchaseService, "create_invoice_accounting_entry", return_value=None
        ):
            response = self.client.post(f"/purchases/invoices/{invoice.id}/approve")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(db.session.get(Product, self.draft_product_id).is_published)
        response = self.client.get("/products")
        self.assertIn(b"Draft-only product", response.data)

    def test_approved_invoice_can_be_reversed_and_approved_again(self):
        invoice = self.create_draft_invoice()
        original_cost = db.session.get(Product, self.draft_product_id).cost_price
        self.assertEqual(db.session.get(Product, self.draft_product_id).sale_price, Decimal("0"))
        self.assertEqual(db.session.get(Product, self.draft_product_id).minimum_stock, Decimal("0"))
        if Account.query.filter_by(code="1301").first() is None:
            db.session.add(Account(
                code="1301",
                name="Inventory",
                account_type="asset",
                normal_balance="debit",
                is_active=True,
            ))
        if Account.query.filter_by(code="2101").first() is None:
            db.session.add(Account(
                code="2101",
                name="Suppliers",
                account_type="liability",
                normal_balance="credit",
                is_active=True,
            ))
        db.session.commit()

        approve_response = self.client.post(f"/purchases/invoices/{invoice.id}/approve")
        self.assertEqual(approve_response.status_code, 302)
        self.assertEqual(invoice.status, "approved")
        self.assertTrue(db.session.get(Product, self.draft_product_id).is_published)
        self.assertEqual(db.session.get(Product, self.draft_product_id).sale_price, Decimal("25"))
        self.assertEqual(db.session.get(Product, self.draft_product_id).minimum_stock, Decimal("7"))
        stock = StockBalance.query.filter_by(product_id=self.draft_product_id).one()
        self.assertEqual(stock.available_quantity, Decimal("2"))
        self.assertNotEqual(db.session.get(Product, self.draft_product_id).cost_price, original_cost)

        original_entry = JournalEntry.query.filter_by(
            source_type="purchase_invoice",
            source_id=invoice.id,
        ).one()

        unapprove_response = self.client.post(f"/purchases/invoices/{invoice.id}/unapprove")
        self.assertEqual(unapprove_response.status_code, 302)
        self.assertEqual(invoice.status, "draft")
        self.assertEqual(original_entry.status, "reversed")
        self.assertIsNotNone(JournalEntry.query.filter_by(reversal_of_id=original_entry.id).one_or_none())
        self.assertEqual(stock.available_quantity, Decimal("0"))
        self.assertEqual(db.session.get(Product, self.draft_product_id).cost_price, original_cost)
        self.assertEqual(db.session.get(Product, self.draft_product_id).sale_price, Decimal("0"))
        self.assertEqual(db.session.get(Product, self.draft_product_id).minimum_stock, Decimal("0"))
        self.assertFalse(db.session.get(Product, self.draft_product_id).is_published)
        self.assertEqual(PurchasePriceHistory.query.filter_by(purchase_invoice_id=invoice.id).count(), 0)

        approve_again_response = self.client.post(f"/purchases/invoices/{invoice.id}/approve")
        self.assertEqual(approve_again_response.status_code, 302)
        self.assertEqual(invoice.status, "approved")
        self.assertEqual(invoice.approval_version, 2)
        self.assertEqual(stock.available_quantity, Decimal("2"))
        self.assertEqual(
            JournalEntry.query.filter_by(
                source_type="purchase_invoice_approval_2",
                source_id=invoice.id,
            ).one().status,
            "approved",
        )
        supplier_balance = db.session.query(
            db.func.sum(SupplierTransaction.credit_amount - SupplierTransaction.debit_amount)
        ).filter_by(supplier_id=self.supplier_id).scalar()
        self.assertEqual(supplier_balance, Decimal("20.0000"))

    def test_invoice_cannot_be_unapproved_after_later_stock_movement(self):
        invoice = self.create_draft_invoice()
        user_id = User.query.filter_by(username="barcode-viewer").one().id

        with patch.object(PurchaseService, "create_invoice_accounting_entry", return_value=None):
            self.client.post(f"/purchases/invoices/{invoice.id}/approve")
        InventoryService.post_movement(
            product_id=self.draft_product_id,
            warehouse_id=self.warehouse_id,
            unit_id=self.piece_unit_id,
            quantity=Decimal("1"),
            direction="out",
            movement_type="test_sale",
            source_type="test_sale",
            source_id=1,
            created_by_id=user_id,
            idempotency_key=f"test-sale-{invoice.id}",
        )
        db.session.commit()

        response = self.client.post(f"/purchases/invoices/{invoice.id}/unapprove")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(invoice.status, "approved")
        stock = StockBalance.query.filter_by(product_id=self.draft_product_id).one()
        self.assertEqual(stock.available_quantity, Decimal("1"))

    def test_order_prints_one_label_for_each_ordered_piece(self):
        response = self.client.get(
            f"/purchases/orders/{self.order_id}/print-barcodes"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("20".encode(), response.data)
        self.assertEqual(response.data.count(b'class="print-label"'), 20)


if __name__ == "__main__":
    unittest.main()