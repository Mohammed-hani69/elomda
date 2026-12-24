from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func

from app.numbers import format_number
from app.document_rules import DocumentRules
from app.modules.accounting.services import AccountingError
from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Warehouse
from app.modules.products.barcode_service import bars_for_text, ensure_product_barcode
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.purchases.models import (
    GoodsReceiving,
    GoodsReceivingLine,
    PurchaseInvoice,
    PurchaseInvoiceItem,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReturn,
    PurchaseReturnLine,
    SupplierPayment,
)
from app.modules.purchases.services import PurchaseError, PurchaseService
from app.modules.inventory.services import InventoryError, InventoryService
from app.modules.suppliers.models import Supplier
from app.modules.suppliers.services import SupplierService
from app.modules.treasury.models import BankAccount, Cashbox, WalletAccount
from app.modules.treasury.services import TreasuryError, TreasuryService
from app.modules.units.models import Unit


purchases_bp = Blueprint("purchases", __name__, url_prefix="/purchases")


def parse_decimal(value, default="0"):
    return DocumentRules.parse_decimal(value, default)


def next_purchase_reference(model, prefix, record_id=None):
    if record_id is None:
        latest = model.query.order_by(model.id.desc()).first()
        record_id = latest.id + 1 if latest else 1
    return f"{prefix}-{datetime.now().strftime('%Y%m%d')}-{record_id:06d}"


def line_arrays():
    product_ids = request.form.getlist("product_ids")
    product_names = request.form.getlist("product_names")
    unit_ids = request.form.getlist("unit_ids")
    unit_codes = request.form.getlist("unit_codes")
    carton_piece_counts = request.form.getlist("carton_piece_counts")
    quantities = request.form.getlist("quantities")
    costs = request.form.getlist("unit_costs")
    sale_prices = request.form.getlist("sale_prices")
    minimum_stocks = request.form.getlist("minimum_stocks")

    lines = []
    for index in range(max(len(product_ids), len(product_names))):
        product_id = product_ids[index] if index < len(product_ids) else ""
        product_name = product_names[index].strip() if index < len(product_names) else ""
        if not product_id and not product_name:
            continue
        sale_price = parse_decimal(sale_prices[index]) if index < len(sale_prices) else None
        minimum_stock = parse_decimal(minimum_stocks[index]) if index < len(minimum_stocks) else None
        lines.append({
            "product_id": int(product_id) if product_id else None,
            "product_name": product_name,
            "unit_id": int(unit_ids[index]) if index < len(unit_ids) and unit_ids[index] else None,
            "unit_code": unit_codes[index] if index < len(unit_codes) else "",
            "carton_piece_count": parse_decimal(carton_piece_counts[index] if index < len(carton_piece_counts) else "0"),
            "quantity": parse_decimal(quantities[index] if index < len(quantities) else "0"),
            "unit_cost": parse_decimal(costs[index] if index < len(costs) else "0"),
            "sale_price": sale_price,
            "sale_price_invalid": index < len(sale_prices) and sale_price is None,
            "minimum_stock": minimum_stock,
            "minimum_stock_invalid": index < len(minimum_stocks) and minimum_stock is None,
        })
    return lines


def purchase_unit(code, name):
    unit = Unit.query.filter_by(code=code).first()
    if unit is None:
        unit = Unit(code=code, name=name, symbol=name, decimal_places=0, is_active=True)
        db.session.add(unit)
        db.session.flush()
    elif not unit.is_active:
        raise PurchaseError(f"وحدة {name} غير نشطة")
    return unit


def resolve_purchase_product(line, update_product_details=True):
    product_name = " ".join(line["product_name"].split())
    if line["sale_price_invalid"]:
        raise PurchaseError("سعر البيع غير صحيح")
    if line["minimum_stock_invalid"]:
        raise PurchaseError("الحد الأدنى للمخزون غير صحيح")
    if line["sale_price"] is not None and line["sale_price"] < 0:
        raise PurchaseError("سعر البيع يجب أن يكون صفرًا أو أكبر")
    if line["minimum_stock"] is not None and line["minimum_stock"] < 0:
        raise PurchaseError("الحد الأدنى للمخزون يجب أن يكون صفرًا أو أكبر")

    product = db.session.get(Product, line["product_id"]) if line["product_id"] else None
    if product is not None and not product.is_active:
        raise PurchaseError("المنتج المحدد غير نشط")

    if product is None and product_name:
        product = Product.query.filter(
            func.lower(Product.name) == product_name.lower(),
            Product.is_active.is_(True),
        ).first()

    unit_code = line["unit_code"]
    if unit_code not in ("PCS", "CTN", "KILO"):
        raise PurchaseError("اختر وحدة القطعة أو الكرتونة أو الكيلو")

    carton_piece_count = line["carton_piece_count"]

    if product is None:
        if not product_name:
            raise PurchaseError("اكتب اسم المنتج")
        if unit_code == "CTN" and (carton_piece_count is None or carton_piece_count <= 0):
            raise PurchaseError("عدد القطع في الكرتونة يجب أن يكون أكبر من صفر")
        if unit_code == "CTN" and carton_piece_count != carton_piece_count.to_integral_value():
            raise PurchaseError("عدد القطع في الكرتونة يجب أن يكون عددًا صحيحًا")
        if unit_code == "KILO":
            selected_unit = purchase_unit("KILO", "ك")
            base_unit = selected_unit
        else:
            piece_unit = purchase_unit("PCS", "قطعة")
            selected_unit = (
                piece_unit
                if unit_code == "PCS"
                else purchase_unit("CTN", "كرتونة")
            )
            base_unit = piece_unit
        carton_piece_count = carton_piece_count or Decimal("1")
        base_cost = line["unit_cost"] / carton_piece_count if unit_code == "CTN" else line["unit_cost"]
        product = Product(
            code=f"PUR-{uuid4().hex[:12].upper()}",
            name=product_name,
            base_unit_id=base_unit.id,
            cost_price=base_cost,
            sale_price=(
                line["sale_price"]
                if update_product_details and line["sale_price"] is not None
                else Decimal("0")
            ),
            minimum_stock=(
                line["minimum_stock"]
                if update_product_details and line["minimum_stock"] is not None
                else Decimal("0")
            ),
            is_active=True,
            is_published=False,
        )
        db.session.add(product)
        db.session.flush()
        product.product_units.append(ProductUnit(
            unit_id=base_unit.id,
            conversion_factor=Decimal("1"),
            is_base_unit=True,
            is_purchase_unit=True,
            is_sale_unit=True,
        ))
        if selected_unit.id != base_unit.id:
            product.product_units.append(ProductUnit(
                unit_id=selected_unit.id,
                conversion_factor=carton_piece_count,
                is_base_unit=False,
                is_purchase_unit=True,
                is_sale_unit=False,
            ))
        line["unit_id"] = selected_unit.id
        line["product_id"] = product.id
        ensure_product_barcode(product, selected_unit.id)
        return product

    product_unit = None
    if line["unit_id"]:
        product_unit = ProductUnit.query.filter_by(
            product_id=product.id,
            unit_id=line["unit_id"],
            is_purchase_unit=True,
        ).first()
        if product_unit and product_unit.unit.code != unit_code:
            raise PurchaseError("الوحدة المحددة لا تطابق نوع الوحدة المختار")
    if product_unit is None:
        product_unit = ProductUnit.query.join(Unit).filter(
            ProductUnit.product_id == product.id,
            ProductUnit.is_purchase_unit.is_(True),
            Unit.code == unit_code,
        ).first()
    if product_unit is None and unit_code == "CTN":
        if carton_piece_count is None or carton_piece_count <= 0:
            raise PurchaseError("عدد القطع في الكرتونة يجب أن يكون أكبر من صفر")
        if carton_piece_count != carton_piece_count.to_integral_value():
            raise PurchaseError("عدد القطع في الكرتونة يجب أن يكون عددًا صحيحًا")
        piece_unit = Unit.query.filter_by(id=product.base_unit_id).first()
        if piece_unit and piece_unit.code == "PCS":
            carton_unit = purchase_unit("CTN", "كرتونة")
            product_unit = ProductUnit(
                product_id=product.id,
                unit_id=carton_unit.id,
                conversion_factor=carton_piece_count,
                is_base_unit=False,
                is_purchase_unit=True,
                is_sale_unit=False,
            )
            db.session.add(product_unit)
    if product_unit is None:
        raise PurchaseError("الوحدة المحددة غير مضافة كوحدة شراء لهذا المنتج")

    line["product_id"] = product.id
    line["unit_id"] = product_unit.unit_id
    if update_product_details and line["sale_price"] is not None:
        product.sale_price = line["sale_price"]
    if update_product_details and line["minimum_stock"] is not None:
        product.minimum_stock = line["minimum_stock"]
    ensure_product_barcode(product, product_unit.unit_id)
    return product


@purchases_bp.route("/products/search")
@permission_required("purchases.create")
def search_purchase_products():
    search = request.args.get("q", "").strip()
    if len(search) < 2:
        return jsonify(products=[])

    pattern = f"%{search}%"
    products = Product.query.outerjoin(ProductBarcode).filter(
        Product.is_active.is_(True),
        Product.is_published.is_(True),
        db.or_(
            Product.name.ilike(pattern),
            Product.code.ilike(pattern),
            db.and_(ProductBarcode.is_active.is_(True), ProductBarcode.barcode.ilike(pattern)),
        ),
    ).distinct().order_by(Product.name.asc()).limit(10).all()
    return jsonify(products=[
        {
            "id": product.id,
            "name": product.name,
            "code": product.code,
            "sale_price": str(product.sale_price or 0),
            "minimum_stock": str(product.minimum_stock or 0),
            "units": [
                {
                    "id": product_unit.unit_id,
                    "code": product_unit.unit.code,
                    "name": product_unit.unit.name,
                }
                for product_unit in product.product_units
                if product_unit.is_purchase_unit
                and product_unit.unit.code in ("PCS", "CTN", "KILO")
                and product_unit.unit.is_active
            ],
        }
        for product in products
    ])


@purchases_bp.route("/orders", methods=["GET"])
@permission_required("purchases.view")
def orders():
    return redirect(url_for("purchases.invoices"))


@purchases_bp.route("/orders/new", methods=["GET", "POST"])
@permission_required("purchases.create")
def create_order():
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name.asc()).all()
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()

    if request.method == "POST":
        try:
            lines = line_arrays()
            if not lines:
                raise PurchaseError("يجب إضافة صنف واحد على الأقل")

            payment_type = request.form.get("payment_type", "credit")
            if payment_type not in {"cash", "credit"}:
                raise PurchaseError("اختر نوع دفع صحيح")
            paid_amount = parse_decimal(request.form.get("paid_amount"), "0")
            if paid_amount is None or paid_amount < 0:
                raise PurchaseError("قيمة المدفوع غير صحيحة")
            destination_fields = {}
            payment_method = None
            if paid_amount > 0 or payment_type == "cash":
                destination_fields = TreasuryService.destination_fields(
                    request.form.get("destination")
                )
                payment_method = TreasuryService.validate_payment_method(
                    request.form.get("payment_method")
                )

            order = PurchaseOrder(
                reference=f"TMP-{uuid4().hex}",
                supplier_id=int(request.form.get("supplier_id") or 0),
                warehouse_id=int(request.form.get("warehouse_id") or 0),
                discount_amount=parse_decimal(request.form.get("discount_amount"), "0"),
                extra_expenses=parse_decimal(request.form.get("extra_expenses"), "0"),
                tax_amount=parse_decimal(request.form.get("tax_amount"), "0"),
                created_by_id=get_current_user().id,
            )
            db.session.add(order)
            db.session.flush()
            order.reference = next_purchase_reference(PurchaseOrder, "PO", order.id)
            suffix = 1
            while PurchaseOrder.query.filter(
                PurchaseOrder.id != order.id,
                PurchaseOrder.reference == order.reference,
            ).first():
                order.reference = f"{next_purchase_reference(PurchaseOrder, 'PO', order.id)}-{suffix}"
                suffix += 1

            subtotal = Decimal("0")
            for line in lines:
                if line["quantity"] is None or line["unit_cost"] is None or line["quantity"] <= 0:
                    raise PurchaseError("تحقق من كميات وتكاليف أصناف الطلب")
                resolve_purchase_product(line)
                line_total = line["quantity"] * line["unit_cost"]
                db.session.add(PurchaseOrderItem(
                    purchase_order_id=order.id,
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    quantity=line["quantity"],
                    unit_cost=line["unit_cost"],
                    discount_amount=0,
                    tax_amount=0,
                    line_total=line_total,
                ))
                subtotal += line_total

            order.total_amount = subtotal + (order.extra_expenses or 0) - (order.discount_amount or 0) + (order.tax_amount or 0)
            if payment_type == "cash":
                if paid_amount not in (Decimal("0"), order.total_amount):
                    raise PurchaseError("يجب أن يكون المدفوع النقدي مساويًا لإجمالي الفاتورة")
                paid_amount = order.total_amount
            if paid_amount > order.total_amount:
                raise PurchaseError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")

            invoice = PurchaseInvoice(
                reference=f"TMP-{uuid4().hex}",
                purchase_order_id=order.id,
                supplier_id=order.supplier_id,
                warehouse_id=order.warehouse_id,
                payment_type=payment_type,
                discount_amount=order.discount_amount,
                extra_expenses=order.extra_expenses,
                tax_amount=order.tax_amount,
                subtotal=subtotal,
                total_amount=order.total_amount,
                paid_amount=paid_amount,
                **destination_fields,
                payment_method=payment_method,
                created_by_id=get_current_user().id,
            )
            db.session.add(invoice)
            db.session.flush()
            invoice.reference = next_purchase_reference(PurchaseInvoice, "PINV", invoice.id)
            suffix = 1
            while PurchaseInvoice.query.filter(
                PurchaseInvoice.id != invoice.id,
                PurchaseInvoice.reference == invoice.reference,
            ).first():
                invoice.reference = (
                    f"{next_purchase_reference(PurchaseInvoice, 'PINV', invoice.id)}-{suffix}"
                )
                suffix += 1

            for order_item in order.items:
                db.session.add(PurchaseInvoiceItem(
                    purchase_invoice_id=invoice.id,
                    purchase_order_item_id=order_item.id,
                    product_id=order_item.product_id,
                    unit_id=order_item.unit_id,
                    quantity=order_item.quantity,
                    unit_cost=order_item.unit_cost,
                    discount_amount=order_item.discount_amount,
                    tax_amount=order_item.tax_amount,
                    line_total=order_item.line_total,
                ))
            db.session.commit()
            flash("تم إنشاء فاتورة المشتريات", "success")
            return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))
        except (PurchaseError, TreasuryError, TypeError, ValueError) as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template(
        "modules/purchases/order_form.html",
        suppliers=suppliers,
        warehouses=warehouses,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        purchase_reference=next_purchase_reference(PurchaseInvoice, "PINV"),
    )


@purchases_bp.route("/orders/<int:order_id>")
@permission_required("purchases.view")
def order_detail(order_id):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        flash("مستند المشتريات غير موجود", "error")
        return redirect(url_for("purchases.orders"))
    invoice = PurchaseInvoice.query.filter_by(purchase_order_id=order.id).first()
    if invoice is not None:
        return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))
    return render_template("modules/purchases/order_detail.html", order=order, invoice=invoice)


@purchases_bp.route("/orders/<int:order_id>/print-barcodes")
@permission_required("purchases.view")
def print_order_barcodes(order_id):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        flash("مستند المشتريات غير موجود", "error")
        return redirect(url_for("purchases.orders"))

    labels = []
    changed = False
    try:
        for item in order.items:
            piece_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                item.quantity,
            )
            if piece_quantity != piece_quantity.to_integral_value():
                raise PurchaseError(
                    f"كمية {item.product.name} بعد تحويلها إلى الوحدة الأساسية ليست عددًا صحيحًا"
                )
            quantity = int(piece_quantity)
            if quantity <= 0:
                raise PurchaseError(f"كمية {item.product.name} لا تحتوي على قطع قابلة لطباعة الباركود")

            barcode, barcode_changed = ensure_product_barcode(
                item.product,
                item.product.base_unit_id,
            )
            changed = changed or barcode_changed
            labels.append({
                "product": item.product,
                "unit": item.product.base_unit,
                "barcode": barcode.barcode,
                "bars": bars_for_text(barcode.barcode),
                "quantity": quantity,
            })
    except (InventoryError, PurchaseError) as error:
        db.session.rollback()
        flash(str(error), "error")
        invoice = PurchaseInvoice.query.filter_by(purchase_order_id=order.id).first()
        if invoice is not None:
            return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))
        return redirect(url_for("purchases.order_detail", order_id=order.id))

    if changed:
        db.session.commit()

    return render_template(
        "modules/purchases/print_invoice_barcodes.html",
        order=order,
        labels=labels,
    )


@purchases_bp.route("/orders/<int:order_id>/print")
@permission_required("purchases.view")
def print_order(order_id):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        flash("طلب الشراء غير موجود", "error")
        return redirect(url_for("purchases.orders"))
    return render_template("modules/purchases/print_order.html", order=order)


@purchases_bp.route("/orders/<int:order_id>/approve", methods=["POST"])
@permission_required("purchases.approve")
def approve_order(order_id):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        flash("مستند المشتريات غير موجود", "error")
        return redirect(url_for("purchases.orders"))
    try:
        PurchaseService.approve_order(order, get_current_user().id)
        flash("تم اعتماد فاتورة المشتريات وتحديث المخزون وحساب المورد", "success")
    except (PurchaseError, InventoryError, TreasuryError) as error:
        db.session.rollback()
        flash(str(error), "error")
    invoice = PurchaseInvoice.query.filter_by(purchase_order_id=order.id).first()
    if invoice is not None:
        return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))
    return redirect(url_for("purchases.order_detail", order_id=order.id))


@purchases_bp.route("/orders/<int:order_id>/receive-remaining", methods=["POST"])
@permission_required("purchases.approve")
def receive_order_remaining(order_id):
    order = db.session.get(PurchaseOrder, order_id)
    if order is None:
        flash("طلب الشراء غير موجود", "error")
        return redirect(url_for("purchases.orders"))
    try:
        count = PurchaseService.receive_order_remaining(
            order,
            get_current_user().id,
        )
        flash(f"تم ترحيل الكميات المتبقية لعدد {count} من الأصناف إلى مخزن الطلب", "success")
    except (PurchaseError, InventoryError, AccountingError, TreasuryError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("purchases.order_detail", order_id=order.id))


@purchases_bp.route("/invoices", methods=["GET"])
@permission_required("purchases.view")
def invoices():
    invoices = PurchaseInvoice.query.order_by(PurchaseInvoice.created_at.desc()).all()
    return render_template("modules/purchases/invoices.html", invoices=invoices)


@purchases_bp.route("/invoices/<int:invoice_id>/edit", methods=["GET", "POST"])
@purchases_bp.route("/invoices/new", methods=["GET", "POST"])
@permission_required("purchases.create")
def create_invoice(invoice_id=None):
    invoice = db.session.get(PurchaseInvoice, invoice_id) if invoice_id else None
    if invoice_id and invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    if invoice is not None and invoice.status != "draft":
        flash("لا يمكن تعديل فاتورة معتمدة", "error")
        return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))

    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name.asc()).all()
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    approved_orders = PurchaseOrder.query.filter_by(status="approved").order_by(PurchaseOrder.created_at.desc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()

    if request.method == "POST":
        try:
            lines = line_arrays()
            if not lines:
                raise PurchaseError("يجب إضافة صنف واحد على الأقل")

            purchase_order_id = int(request.form.get("purchase_order_id") or 0) or None
            purchase_order = db.session.get(PurchaseOrder, purchase_order_id) if purchase_order_id else None
            order_items_by_product_unit = {}
            matched_order_item_ids = set()
            supplier_id = int(request.form.get("supplier_id") or 0)
            warehouse_id = int(request.form.get("warehouse_id") or 0)
            if purchase_order_id:
                if purchase_order is None or purchase_order.status != "approved":
                    raise PurchaseError("اختر طلب شراء معتمدًا")
                if purchase_order.supplier_id != supplier_id or purchase_order.warehouse_id != warehouse_id:
                    raise PurchaseError("يجب أن يطابق المورد والمخزن طلب الشراء المحدد")
                for order_item in purchase_order.items:
                    key = (order_item.product_id, order_item.unit_id)
                    order_items_by_product_unit.setdefault(key, []).append(order_item)

            paid_amount = parse_decimal(request.form.get("paid_amount"), "0")
            destination_fields = {}
            payment_method = None
            if paid_amount is None or paid_amount < 0:
                raise PurchaseError("قيمة المدفوع غير صحيحة")
            payment_type = request.form.get("payment_type", "credit")
            if payment_type not in {"cash", "credit"}:
                raise PurchaseError("اختر نوع دفع صحيح")
            if paid_amount > 0 or payment_type == "cash":
                destination_fields = TreasuryService.destination_fields(request.form.get("destination"))
                payment_method = TreasuryService.validate_payment_method(request.form.get("payment_method"))

            if invoice is None:
                invoice = PurchaseInvoice(
                    reference=f"TMP-{uuid4().hex}",
                    purchase_order_id=purchase_order_id,
                    supplier_id=supplier_id,
                    warehouse_id=warehouse_id,
                    payment_type=payment_type,
                    paid_amount=paid_amount,
                    **destination_fields,
                    payment_method=payment_method,
                    created_by_id=get_current_user().id,
                )
                db.session.add(invoice)
                db.session.flush()
                invoice.reference = next_purchase_reference(PurchaseInvoice, "PINV", invoice.id)
                suffix = 1
                while PurchaseInvoice.query.filter(
                    PurchaseInvoice.id != invoice.id,
                    PurchaseInvoice.reference == invoice.reference,
                ).first():
                    invoice.reference = f"{next_purchase_reference(PurchaseInvoice, 'PINV', invoice.id)}-{suffix}"
                    suffix += 1
            else:
                for item in invoice.items:
                    db.session.delete(item)
                db.session.flush()

            invoice.purchase_order_id = purchase_order_id
            invoice.supplier_id = supplier_id
            invoice.warehouse_id = warehouse_id
            invoice.payment_type = payment_type
            invoice.discount_amount = parse_decimal(request.form.get("discount_amount"), "0")
            invoice.extra_expenses = parse_decimal(request.form.get("extra_expenses"), "0")
            invoice.tax_amount = parse_decimal(request.form.get("tax_amount"), "0")
            invoice.paid_amount = paid_amount
            invoice.cashbox_id = destination_fields.get("cashbox_id")
            invoice.bank_account_id = destination_fields.get("bank_account_id")
            invoice.wallet_account_id = destination_fields.get("wallet_account_id")
            invoice.payment_method = payment_method

            subtotal = Decimal("0")
            for line in lines:
                if line["quantity"] is None or line["unit_cost"] is None or line["quantity"] <= 0:
                    raise PurchaseError("تحقق من كميات وتكاليف أصناف الفاتورة")
                resolve_purchase_product(line, update_product_details=False)
                order_item = None
                if purchase_order is not None:
                    key = (line["product_id"], line["unit_id"])
                    order_item = next(
                        (
                            candidate
                            for candidate in order_items_by_product_unit.get(key, [])
                            if candidate.id not in matched_order_item_ids
                        ),
                        None,
                    )
                    if order_item is None:
                        raise PurchaseError("أحد أصناف الفاتورة لا ينتمي إلى طلب الشراء المحدد")
                    already_invoiced_quantity = db.session.query(
                        func.coalesce(func.sum(PurchaseInvoiceItem.quantity), 0)
                    ).filter_by(purchase_order_item_id=order_item.id).scalar()
                    if already_invoiced_quantity + line["quantity"] > order_item.quantity:
                        raise PurchaseError("كمية الفاتورة تتجاوز كمية الصنف في طلب الشراء")
                    matched_order_item_ids.add(order_item.id)
                line_total = line["quantity"] * line["unit_cost"]
                db.session.add(PurchaseInvoiceItem(
                    purchase_invoice_id=invoice.id,
                    purchase_order_item_id=order_item.id if order_item else None,
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    quantity=line["quantity"],
                    unit_cost=line["unit_cost"],
                    discount_amount=0,
                    tax_amount=0,
                    line_total=line_total,
                    sale_price=line["sale_price"],
                    minimum_stock=line["minimum_stock"],
                ))
                subtotal += line_total

            invoice.subtotal = subtotal
            invoice.total_amount = subtotal + (invoice.extra_expenses or 0) - (invoice.discount_amount or 0) + (invoice.tax_amount or 0)
            if invoice.payment_type == "cash":
                if invoice.paid_amount not in (Decimal("0"), invoice.total_amount):
                    raise PurchaseError("يجب أن يكون المدفوع النقدي مساويًا لإجمالي الفاتورة")
                invoice.paid_amount = invoice.total_amount
            if invoice.paid_amount > invoice.total_amount:
                raise PurchaseError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")
            db.session.commit()
            flash("تم حفظ فاتورة المشتريات", "success")
            return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))
        except (PurchaseError, TreasuryError, TypeError, ValueError) as error:
            db.session.rollback()
            flash(str(error), "error")

    initial_lines = []
    selected_destination = ""
    if invoice is not None:
        if invoice.cashbox_id:
            selected_destination = f"cashbox:{invoice.cashbox_id}"
        elif invoice.bank_account_id:
            selected_destination = f"bank:{invoice.bank_account_id}"
        elif invoice.wallet_account_id:
            selected_destination = f"wallet:{invoice.wallet_account_id}"
        initial_lines = [
            {
                "product_id": item.product_id,
                "product_name": item.product.name,
                "unit_id": item.unit_id,
                "unit_code": item.unit.code,
                "quantity": str(format_number(item.quantity)),
                "unit_cost": str(format_number(item.unit_cost)),
                "sale_price": str(format_number(item.sale_price if item.sale_price is not None else item.product.sale_price or 0)),
                "minimum_stock": str(format_number(item.minimum_stock if item.minimum_stock is not None else item.product.minimum_stock or 0)),
                "units": [
                    {
                        "id": product_unit.unit_id,
                        "code": product_unit.unit.code,
                        "name": product_unit.unit.name,
                    }
                    for product_unit in item.product.product_units
                    if product_unit.is_purchase_unit
                    and product_unit.unit.code in ("PCS", "CTN", "KILO")
                    and product_unit.unit.is_active
                ],
            }
            for item in invoice.items
        ]

    return render_template(
        "modules/purchases/invoice_form.html",
        suppliers=suppliers,
        warehouses=warehouses,
        approved_orders=approved_orders,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        purchase_reference=invoice.reference if invoice else next_purchase_reference(PurchaseInvoice, "PINV"),
        invoice=invoice,
        initial_lines=initial_lines,
        selected_destination=selected_destination,
    )


@purchases_bp.route("/invoices/<int:invoice_id>/delete", methods=["POST"])
@permission_required("purchases.create")
def delete_invoice(invoice_id):
    invoice = db.session.get(PurchaseInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    if invoice.status != "draft":
        flash("لا يمكن حذف فاتورة معتمدة", "error")
        return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))

    for item in invoice.items:
        db.session.delete(item)
    db.session.delete(invoice)
    db.session.commit()
    flash("تم حذف فاتورة المشتريات غير المعتمدة", "success")
    return redirect(url_for("purchases.invoices"))


@purchases_bp.route("/invoices/<int:invoice_id>")
@permission_required("purchases.view")
def invoice_detail(invoice_id):
    invoice = db.session.get(PurchaseInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    return render_template("modules/purchases/invoice_detail.html", invoice=invoice)


@purchases_bp.route("/invoices/<int:invoice_id>/print-barcodes")
@permission_required("purchases.view")
def print_invoice_barcodes(invoice_id):
    invoice = db.session.get(PurchaseInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))

    labels = []
    changed = False
    try:
        for item in invoice.items:
            piece_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                item.quantity,
            )
            if piece_quantity != piece_quantity.to_integral_value():
                raise PurchaseError(
                    f"كمية {item.product.name} بعد تحويلها إلى الوحدة الأساسية ليست عددًا صحيحًا"
                )
            quantity = int(piece_quantity)
            if quantity <= 0:
                raise PurchaseError(f"كمية {item.product.name} لا تحتوي على قطع قابلة لطباعة الباركود")

            barcode, barcode_changed = ensure_product_barcode(
                item.product,
                item.product.base_unit_id,
            )
            changed = changed or barcode_changed
            labels.append({
                "product": item.product,
                "unit": item.product.base_unit,
                "barcode": barcode.barcode,
                "bars": bars_for_text(barcode.barcode),
                "quantity": quantity,
            })
    except (InventoryError, PurchaseError) as error:
        db.session.rollback()
        flash(str(error), "error")
        return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))

    if changed:
        db.session.commit()

    return render_template(
        "modules/purchases/print_invoice_barcodes.html",
        invoice=invoice,
        labels=labels,
    )


@purchases_bp.route("/invoices/<int:invoice_id>/print")
@permission_required("purchases.view")
def print_invoice(invoice_id):
    invoice = db.session.get(PurchaseInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    return render_template("modules/purchases/print_invoice.html", invoice=invoice)


@purchases_bp.route("/invoices/<int:invoice_id>/approve", methods=["POST"])
@permission_required("purchases.approve")
def approve_invoice(invoice_id):
    invoice = PurchaseInvoice.query.filter(PurchaseInvoice.id == invoice_id).with_for_update().first()
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    approved = False
    try:
        PurchaseService.approve_invoice(invoice, get_current_user().id, commit=False)
        db.session.commit()
        approved = True
    except (PurchaseError, InventoryError, TreasuryError, AccountingError) as error:
        db.session.rollback()
        flash(str(error), "error")
    if approved:
        flash("تم اعتماد فاتورة المشتريات وإضافة الأصناف إلى المخزن المحدد", "success")
    return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))


@purchases_bp.route("/invoices/<int:invoice_id>/unapprove", methods=["POST"])
@permission_required("purchases.approve")
def unapprove_invoice(invoice_id):
    invoice = PurchaseInvoice.query.filter(PurchaseInvoice.id == invoice_id).with_for_update().first()
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    try:
        PurchaseService.unapprove_invoice(invoice, get_current_user().id, commit=False)
        db.session.commit()
        flash("تم إرجاع فاتورة المشتريات إلى مسودة وعكس آثار اعتمادها", "success")
    except (PurchaseError, InventoryError, AccountingError, TreasuryError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))


@purchases_bp.route("/invoices/<int:invoice_id>/receive-remaining", methods=["POST"])
@permission_required("purchases.receive")
def receive_invoice_remaining(invoice_id):
    invoice = db.session.get(PurchaseInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة الشراء غير موجودة", "error")
        return redirect(url_for("purchases.invoices"))
    try:
        count = PurchaseService.receive_invoice_remaining(
            invoice,
            get_current_user().id,
        )
        flash(f"تم استلام الكميات المتبقية لعدد {count} من الأصناف في مخزن الفاتورة", "success")
    except (PurchaseError, InventoryError, AccountingError, TreasuryError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("purchases.invoice_detail", invoice_id=invoice.id))


@purchases_bp.route("/receiving", methods=["GET", "POST"])
@permission_required("purchases.receive")
def receiving():
    approved_invoices = PurchaseInvoice.query.filter(
        PurchaseInvoice.status == "approved",
        PurchaseInvoice.items.any(
            PurchaseInvoiceItem.received_quantity < PurchaseInvoiceItem.quantity
        ),
    ).order_by(PurchaseInvoice.created_at.desc()).all()

    if request.method == "POST":
        try:
            invoice = db.session.get(PurchaseInvoice, int(request.form.get("purchase_invoice_id") or 0))
            if invoice is None:
                raise PurchaseError("فاتورة الشراء غير موجودة")
            if invoice.status != "approved":
                raise PurchaseError("يجب اعتماد فاتورة المشتريات قبل الاستلام")

            receiving = GoodsReceiving(
                reference=request.form.get("reference", "").strip(),
                purchase_invoice_id=invoice.id,
                warehouse_id=invoice.warehouse_id,
                created_by_id=get_current_user().id,
            )
            if not receiving.reference:
                raise PurchaseError("رقم مستند الاستلام مطلوب")

            db.session.add(receiving)
            db.session.flush()

            item_ids = request.form.getlist("invoice_item_ids")
            quantities = request.form.getlist("received_quantities")
            valid_lines = 0
            if not item_ids:
                raise PurchaseError("يجب تحديد أصناف للاستلام")

            for index, item_id in enumerate(item_ids):
                quantity = parse_decimal(quantities[index] if index < len(quantities) else "0")
                if quantity is None or quantity <= 0:
                    continue
                item = db.session.get(PurchaseInvoiceItem, int(item_id))
                if item is None or item.purchase_invoice_id != invoice.id:
                    raise PurchaseError("أحد أصناف الاستلام لا ينتمي إلى الفاتورة المحددة")
                db.session.add(GoodsReceivingLine(
                    goods_receiving_id=receiving.id,
                    purchase_invoice_item_id=item.id,
                    quantity=quantity,
                ))
                valid_lines += 1

            if valid_lines == 0:
                raise PurchaseError("يجب إدخال كمية فعالة للاستلام")

            PurchaseService.approve_receiving(receiving, get_current_user().id)
            flash("تم اعتماد استلام البضاعة وتحديث المخزون", "success")
            return redirect(url_for("purchases.receiving"))
        except (PurchaseError, InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    receiving_documents = GoodsReceiving.query.order_by(GoodsReceiving.created_at.desc()).limit(100).all()
    return render_template("modules/purchases/receiving.html", invoices=approved_invoices, receiving_documents=receiving_documents)


@purchases_bp.route("/returns", methods=["GET", "POST"])
@permission_required("purchases.return")
def purchase_returns():
    approved_invoices = PurchaseInvoice.query.filter_by(status="approved").order_by(PurchaseInvoice.created_at.desc()).all()

    if request.method == "POST":
        try:
            invoice = db.session.get(PurchaseInvoice, int(request.form.get("purchase_invoice_id") or 0))
            if invoice is None:
                raise PurchaseError("فاتورة الشراء غير موجودة")

            purchase_return = PurchaseReturn(
                reference=request.form.get("reference", "").strip(),
                purchase_invoice_id=invoice.id,
                warehouse_id=int(request.form.get("warehouse_id") or invoice.warehouse_id),
                reason=request.form.get("reason", "").strip(),
                created_by_id=get_current_user().id,
            )
            db.session.add(purchase_return)
            db.session.flush()

            total = Decimal("0")
            valid_lines = 0
            item_ids = request.form.getlist("invoice_item_ids")
            quantities = request.form.getlist("return_quantities")
            stock_conditions = request.form.getlist("stock_conditions")
            for index, item_id in enumerate(item_ids):
                quantity = parse_decimal(quantities[index] if index < len(quantities) else "0")
                if quantity is None or quantity <= 0:
                    continue
                item = db.session.get(PurchaseInvoiceItem, int(item_id))
                if item is None:
                    raise PurchaseError("صنف المرتجع غير موجود")
                line_total = quantity * item.unit_cost
                db.session.add(PurchaseReturnLine(
                    purchase_return_id=purchase_return.id,
                    purchase_invoice_item_id=item.id,
                    quantity=quantity,
                    unit_cost=item.unit_cost,
                    line_total=line_total,
                    stock_condition=(stock_conditions[index] if index < len(stock_conditions) else "good"),
                ))
                total += line_total
                valid_lines += 1

            if valid_lines == 0:
                raise PurchaseError("يجب إدخال صنف مرتجع واحد على الأقل")
            purchase_return.total_amount = total
            PurchaseService.approve_return(purchase_return, get_current_user().id)
            flash("تم اعتماد مرتجع المشتريات وتحديث المخزون", "success")
            return redirect(url_for("purchases.purchase_returns"))
        except (PurchaseError, InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    returns = PurchaseReturn.query.order_by(PurchaseReturn.created_at.desc()).limit(100).all()
    return render_template("modules/purchases/returns.html", invoices=approved_invoices, returns=returns)


@purchases_bp.route("/returns/<int:return_id>")
@permission_required("purchases.view")
def purchase_return_detail(return_id):
    purchase_return = db.session.get(PurchaseReturn, return_id)
    if purchase_return is None:
        flash("مرتجع المشتريات غير موجود", "error")
        return redirect(url_for("purchases.purchase_returns"))
    return render_template("modules/purchases/return_detail.html", purchase_return=purchase_return)


@purchases_bp.route("/returns/<int:return_id>/print")
@permission_required("purchases.view")
def print_purchase_return(return_id):
    purchase_return = db.session.get(PurchaseReturn, return_id)
    if purchase_return is None:
        flash("مرتجع المشتريات غير موجود", "error")
        return redirect(url_for("purchases.purchase_returns"))
    return render_template("modules/purchases/print_return.html", purchase_return=purchase_return)


@purchases_bp.route("/payments", methods=["GET", "POST"])
@permission_required("purchases.pay")
def payments():
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name.asc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()

    if request.method == "POST":
        try:
            supplier = db.session.get(Supplier, int(request.form.get("supplier_id") or 0))
            if supplier is None:
                raise PurchaseError("اختر المورد")
            payment = PurchaseService.register_supplier_payment(
                supplier=supplier,
                amount_value=request.form.get("amount"),
                destination=request.form.get("destination"),
                payment_method=request.form.get("payment_method"),
                notes=request.form.get("notes", ""),
                created_by_id=get_current_user().id,
            )
            flash("تم تسجيل دفعة المورد وخصمها من الحساب المالي", "success")
            return redirect(url_for("purchases.supplier_payment_receipt", payment_id=payment.id))
        except (PurchaseError, TreasuryError, TypeError, ValueError) as error:
            db.session.rollback()
            flash(str(error), "error")

    payments = SupplierPayment.query.order_by(SupplierPayment.payment_date.desc()).limit(100).all()
    return render_template(
        "modules/purchases/payments.html",
        suppliers=suppliers,
        payments=payments,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
    )


@purchases_bp.route("/suppliers/<int:supplier_id>/payments/new", methods=["GET", "POST"])
@permission_required("purchases.pay")
def create_supplier_payment(supplier_id):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        flash("المورد غير موجود", "error")
        return redirect(url_for("suppliers.index"))

    if request.method == "POST":
        try:
            payment = PurchaseService.register_supplier_payment(
                supplier=supplier,
                amount_value=request.form.get("amount"),
                destination=request.form.get("destination"),
                payment_method=request.form.get("payment_method"),
                notes=request.form.get("notes", ""),
                created_by_id=get_current_user().id,
            )
            flash("تم تسجيل دفعة المورد وخصمها من الحساب المالي", "success")
            return redirect(url_for(
                "purchases.supplier_payment_receipt",
                payment_id=payment.id,
            ))
        except (PurchaseError, TreasuryError, TypeError, ValueError) as error:
            db.session.rollback()
            flash(str(error), "error")

    balance = SupplierService.account_balance(supplier)
    invoices = PurchaseInvoice.query.filter(
        PurchaseInvoice.supplier_id == supplier.id,
        PurchaseInvoice.status.in_(("approved", "paid")),
        PurchaseInvoice.total_amount > PurchaseInvoice.paid_amount,
    ).order_by(PurchaseInvoice.created_at.asc(), PurchaseInvoice.id.asc()).all()
    invoice_balance = sum(
        (invoice.total_amount - invoice.paid_amount for invoice in invoices),
        Decimal("0"),
    )
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()
    return render_template(
        "modules/purchases/supplier_payment_form.html",
        supplier=supplier,
        balance=balance,
        invoices=invoices,
        invoice_balance=invoice_balance,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        form_amount=request.form.get("amount", ""),
        form_destination=request.form.get("destination", ""),
        form_payment_method=request.form.get("payment_method", "cash"),
        form_notes=request.form.get("notes", ""),
    )


@purchases_bp.route("/payments/<int:payment_id>/print")
@permission_required("purchases.pay")
def supplier_payment_receipt(payment_id):
    payment = db.session.get(SupplierPayment, payment_id)
    if payment is None:
        flash("سند دفع المورد غير موجود", "error")
        return redirect(url_for("purchases.payments"))
    return render_template(
        "modules/purchases/supplier_payment_receipt.html",
        payment=payment,
    )
