from decimal import Decimal
from datetime import datetime
from uuid import uuid4

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Warehouse
from app.modules.customers.models import Customer
from app.modules.inventory.services import InventoryError
from app.modules.products.models import Product, ProductBarcode, ProductUnit
from app.modules.sales.models import (
    CustomerPayment,
    Quotation,
    QuotationItem,
    SalesInvoice,
    SalesInvoiceItem,
    SalesOrder,
    SalesOrderItem,
    SalesReturn,
    SalesReturnLine,
)
from app.modules.sales.services import SalesError, SalesService
from app.modules.treasury.models import BankAccount, Cashbox, WalletAccount
from app.modules.treasury.services import TreasuryError, TreasuryService
from app.numbers import format_number


sales_bp = Blueprint("sales", __name__, url_prefix="/sales")


def next_invoice_reference(invoice_id=None):
    if invoice_id is None:
        latest_invoice = SalesInvoice.query.order_by(SalesInvoice.id.desc()).first()
        invoice_id = latest_invoice.id + 1 if latest_invoice else 1
    return f"INV-{datetime.now().strftime('%Y%m%d')}-{invoice_id:06d}"


def decimal(value, default="0"):
    try:
        return Decimal(str(value or default))
    except Exception:
        return None


def optional_datetime(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise SalesError("صيغة تاريخ السعر غير صحيحة")


def line_items():
    product_ids = request.form.getlist("product_ids")
    unit_ids = request.form.getlist("unit_ids")
    quantities = request.form.getlist("quantities")
    prices = request.form.getlist("unit_prices")
    discounts = request.form.getlist("discounts")
    taxes = request.form.getlist("taxes")

    lines = []
    for index, product_id in enumerate(product_ids):
        if not product_id:
            continue
        lines.append({
            "product_id": int(product_id),
            "unit_id": int(unit_ids[index]) if index < len(unit_ids) else 0,
            "quantity": decimal(quantities[index] if index < len(quantities) else "0"),
            "unit_price": decimal(prices[index] if index < len(prices) else "0"),
            "discount": decimal(discounts[index] if index < len(discounts) else "0"),
            "tax": decimal(taxes[index] if index < len(taxes) else "0"),
        })
    return lines


@sales_bp.route("/quotations", methods=["GET"])
@permission_required("sales.view")
def quotations():
    quotations = Quotation.query.order_by(Quotation.created_at.desc()).all()
    return render_template("modules/sales/quotations.html", quotations=quotations)


@sales_bp.route("/quotations/new", methods=["GET", "POST"])
@permission_required("sales.create")
def create_quotation():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name.asc()).all()
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            lines = line_items()
            if not lines:
                raise SalesError("يجب إضافة صنف واحد على الأقل")

            quotation = Quotation(
                reference=request.form.get("reference", "").strip(),
                customer_id=int(request.form.get("customer_id") or 0),
                warehouse_id=int(request.form.get("warehouse_id") or 0),
                discount_amount=decimal(request.form.get("discount_amount"), "0"),
                tax_amount=decimal(request.form.get("tax_amount"), "0"),
                created_by_id=get_current_user().id,
            )
            if not quotation.reference:
                raise SalesError("رقم عرض السعر مطلوب")

            db.session.add(quotation)
            db.session.flush()
            subtotal = Decimal("0")
            for line in lines:
                if line["quantity"] is None or line["unit_price"] is None or line["quantity"] <= 0:
                    raise SalesError("تحقق من كميات وأسعار الأصناف")
                line_total = line["quantity"] * line["unit_price"] - (line["discount"] or 0) + (line["tax"] or 0)
                db.session.add(QuotationItem(
                    quotation_id=quotation.id,
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    quantity=line["quantity"],
                    unit_price=line["unit_price"],
                    discount_amount=line["discount"] or 0,
                    tax_amount=line["tax"] or 0,
                    line_total=line_total,
                ))
                subtotal += line_total

            quotation.total_amount = subtotal - (quotation.discount_amount or 0) + (quotation.tax_amount or 0)
            db.session.commit()
            flash("تم إنشاء عرض السعر", "success")
            return redirect(url_for("sales.quotations"))
        except (SalesError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template("modules/sales/quotation_form.html", customers=customers, warehouses=warehouses, products=products)


@sales_bp.route("/quotations/<int:quotation_id>/to-order", methods=["POST"])
@permission_required("sales.create")
def quotation_to_order(quotation_id):
    quotation = db.session.get(Quotation, quotation_id)
    if quotation is None:
        flash("عرض السعر غير موجود", "error")
        return redirect(url_for("sales.quotations"))

    order = SalesOrder(
        reference=f"SO-{quotation.reference}",
        quotation_id=quotation.id,
        customer_id=quotation.customer_id,
        warehouse_id=quotation.warehouse_id,
        discount_amount=quotation.discount_amount,
        tax_amount=quotation.tax_amount,
        total_amount=quotation.total_amount,
        created_by_id=get_current_user().id,
    )
    db.session.add(order)
    db.session.flush()
    for item in quotation.items:
        db.session.add(SalesOrderItem(
            sales_order_id=order.id,
            product_id=item.product_id,
            unit_id=item.unit_id,
            quantity=item.quantity,
            unit_price=item.unit_price,
            discount_amount=item.discount_amount,
            tax_amount=item.tax_amount,
            line_total=item.line_total,
        ))
    quotation.status = "converted"
    db.session.commit()
    flash("تم تحويل عرض السعر إلى أمر بيع", "success")
    return redirect(url_for("sales.orders"))


@sales_bp.route("/orders", methods=["GET"])
@permission_required("sales.view")
def orders():
    orders = SalesOrder.query.order_by(SalesOrder.created_at.desc()).all()
    return render_template("modules/sales/orders.html", orders=orders)


@sales_bp.route("/orders/<int:order_id>/to-invoice", methods=["POST"])
@permission_required("sales.create")
def order_to_invoice(order_id):
    order = db.session.get(SalesOrder, order_id)
    if order is None:
        flash("أمر البيع غير موجود", "error")
        return redirect(url_for("sales.orders"))

    invoice = SalesInvoice(
        reference=f"INV-{order.reference}",
        sales_order_id=order.id,
        customer_id=order.customer_id,
        warehouse_id=order.warehouse_id,
        payment_type=request.form.get("payment_type", "credit"),
        discount_amount=order.discount_amount,
        tax_amount=order.tax_amount,
        created_by_id=get_current_user().id,
    )
    db.session.add(invoice)
    db.session.flush()

    try:
        subtotal = Decimal("0")
        valid_items = 0
        for item in order.items:
            remaining = item.quantity - item.invoiced_quantity
            if remaining <= 0:
                continue
            quantity = decimal(request.form.get(f"quantity_{item.id}"), str(remaining))
            if quantity is None or quantity <= 0 or quantity > remaining:
                raise SalesError("كمية الفاتورة تتجاوز الكمية المتبقية لأمر البيع")

            line_total = quantity * item.unit_price - item.discount_amount + item.tax_amount
            db.session.add(SalesInvoiceItem(
                sales_invoice_id=invoice.id,
                sales_order_item_id=item.id,
                product_id=item.product_id,
                unit_id=item.unit_id,
                quantity=quantity,
                unit_price=item.unit_price,
                discount_amount=item.discount_amount,
                tax_amount=item.tax_amount,
                line_total=line_total,
            ))
            subtotal += line_total
            valid_items += 1

        if valid_items == 0:
            raise SalesError("لا توجد كميات متاحة للفوترة")

        invoice.subtotal = subtotal
        invoice.total_amount = subtotal - invoice.discount_amount + invoice.tax_amount
        invoice.paid_amount = decimal(request.form.get("paid_amount"), "0") or 0
        if invoice.payment_type == "cash" and invoice.paid_amount < invoice.total_amount:
            raise SalesError("دفعة الفاتورة النقدية يجب أن تغطي الإجمالي")
        if invoice.paid_amount > invoice.total_amount:
            raise SalesError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")
        SalesService.deduct_invoice_stock(invoice, get_current_user().id)
        db.session.commit()
    except (SalesError, InventoryError, ValueError, TypeError) as error:
        db.session.rollback()
        flash(str(error), "error")
        return redirect(url_for("sales.orders"))
    flash("تم إنشاء فاتورة بيع من أمر البيع", "success")
    return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))


@sales_bp.route("/invoices", methods=["GET"])
@permission_required("sales.view")
def invoices():
    invoices = SalesInvoice.query.order_by(SalesInvoice.created_at.desc()).all()
    return render_template("modules/sales/invoices.html", invoices=invoices)


@sales_bp.route("/invoices/new", methods=["GET", "POST"])
@permission_required("sales.create")
def create_invoice():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name.asc()).all()
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()

    if request.method == "POST":
        try:
            lines = line_items()
            if not lines:
                raise SalesError("يجب إضافة صنف واحد على الأقل")

            paid_amount = decimal(request.form.get("paid_amount"), "0")
            destination_fields = {}
            payment_method = None
            if paid_amount is None or paid_amount < 0:
                raise SalesError("قيمة المدفوع غير صحيحة")
            if paid_amount > 0:
                destination_fields = TreasuryService.destination_fields(request.form.get("destination"))
                payment_method = TreasuryService.validate_payment_method(request.form.get("payment_method"))

            invoice = SalesInvoice(
                reference=f"TMP-{uuid4().hex}",
                customer_id=int(request.form.get("customer_id") or 0),
                warehouse_id=int(request.form.get("warehouse_id") or 0),
                payment_type=request.form.get("payment_type", "credit"),
                discount_amount=decimal(request.form.get("discount_amount"), "0"),
                tax_amount=decimal(request.form.get("tax_amount"), "0"),
                paid_amount=paid_amount,
                **destination_fields,
                payment_method=payment_method,
                created_by_id=get_current_user().id,
            )
            db.session.add(invoice)
            db.session.flush()
            reference = next_invoice_reference(invoice.id)
            suffix = 1
            while SalesInvoice.query.filter_by(reference=reference).first():
                reference = f"{next_invoice_reference(invoice.id)}-{suffix}"
                suffix += 1
            invoice.reference = reference
            db.session.flush()

            subtotal = Decimal("0")
            for line in lines:
                if line["quantity"] is None or line["unit_price"] is None or line["quantity"] <= 0:
                    raise SalesError("تحقق من كميات وأسعار الأصناف")
                product = db.session.get(Product, line["product_id"])
                product_unit = ProductUnit.query.filter_by(
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    is_sale_unit=True,
                ).first()
                if product is None or not product.is_active or product_unit is None:
                    raise SalesError("المنتج أو وحدة البيع غير صالحة")
                line_total = line["quantity"] * line["unit_price"] - (line["discount"] or 0) + (line["tax"] or 0)
                db.session.add(SalesInvoiceItem(
                    sales_invoice_id=invoice.id,
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    quantity=line["quantity"],
                    unit_price=line["unit_price"],
                    discount_amount=line["discount"] or 0,
                    tax_amount=line["tax"] or 0,
                    line_total=line_total,
                ))
                subtotal += line_total

            invoice.subtotal = subtotal
            invoice.total_amount = subtotal - (invoice.discount_amount or 0) + (invoice.tax_amount or 0)
            if invoice.payment_type == "cash" and invoice.paid_amount < invoice.total_amount:
                raise SalesError("دفعة الفاتورة النقدية يجب أن تساوي الإجمالي")
            if invoice.paid_amount > invoice.total_amount:
                raise SalesError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")
            SalesService.deduct_invoice_stock(invoice, get_current_user().id)
            db.session.commit()
            flash("تم إنشاء فاتورة البيع وخصم الكميات من المخزن", "success")
            return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))
        except (SalesError, TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template(
        "modules/sales/invoice_form.html",
        customers=customers,
        warehouses=warehouses,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        invoice_reference=next_invoice_reference(),
    )


@sales_bp.route("/invoices/products-search")
@permission_required("sales.create")
def invoice_products_search():
    search = request.args.get("q", "").strip()
    if len(search) < 2:
        return jsonify(products=[])

    pattern = f"%{search}%"
    products = Product.query.outerjoin(ProductBarcode).filter(
        Product.is_active.is_(True),
        Product.product_units.any(ProductUnit.is_sale_unit.is_(True)),
        db.or_(
            Product.name.ilike(pattern),
            Product.code.ilike(pattern),
            db.and_(ProductBarcode.is_active.is_(True), ProductBarcode.barcode.ilike(pattern)),
        ),
    ).distinct().order_by(Product.name.asc()).limit(12).all()

    return jsonify(products=[
        {
            "product_id": product.id,
            "product_name": product.name,
            "code": product.code,
            "units": [
                {
                    "unit_id": product_unit.unit_id,
                    "unit_name": product_unit.unit.name,
                    "sale_price": format_number(product.sale_price * product_unit.conversion_factor),
                }
                for product_unit in product.product_units
                if product_unit.is_sale_unit
            ],
        }
        for product in products
    ])


@sales_bp.route("/invoices/product-by-barcode")
@permission_required("sales.create")
def invoice_product_by_barcode():
    barcode_value = request.args.get("barcode", "").strip()
    if not barcode_value:
        return jsonify(error="أدخل الباركود أولًا"), 400

    barcode = ProductBarcode.query.filter_by(barcode=barcode_value, is_active=True).first()
    if barcode is None or not barcode.product.is_active:
        return jsonify(error="لم يتم العثور على منتج نشط بهذا الباركود"), 404

    product_unit = ProductUnit.query.filter_by(
        product_id=barcode.product_id,
        unit_id=barcode.unit_id,
        is_sale_unit=True,
    ).first()
    if product_unit is None:
        return jsonify(error="وحدة هذا الباركود غير مفعّلة للبيع"), 422

    return jsonify(
        product_id=barcode.product_id,
        product_name=barcode.product.name,
        sale_price=format_number(barcode.product.sale_price * product_unit.conversion_factor),
        unit_id=product_unit.unit_id,
        unit_name=product_unit.unit.name,
        barcode=barcode.barcode,
    )


@sales_bp.route("/invoices/<int:invoice_id>")
@permission_required("sales.view")
def invoice_detail(invoice_id):
    invoice = db.session.get(SalesInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    return render_template("modules/sales/invoice_detail.html", invoice=invoice)


@sales_bp.route("/invoices/<int:invoice_id>/approve", methods=["POST"])
@permission_required("sales.approve")
def approve_invoice(invoice_id):
    invoice = db.session.get(SalesInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    try:
        SalesService.approve_invoice(invoice, get_current_user().id)
        flash("تم اعتماد الفاتورة وتأكيد أثرها على المخزون والحسابات", "success")
    except (SalesError, InventoryError, ValueError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))


@sales_bp.route("/invoices/<int:invoice_id>/cancel", methods=["POST"])
@permission_required("sales.cancel")
def cancel_invoice(invoice_id):
    invoice = db.session.get(SalesInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    try:
        SalesService.cancel_invoice(invoice, get_current_user().id, request.form.get("reason", "إلغاء فاتورة بيع").strip())
        flash("تم إلغاء الفاتورة بحركات عكسية", "success")
    except (SalesError, InventoryError, ValueError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))


@sales_bp.route("/invoices/<int:invoice_id>/print")
@permission_required("sales.view")
def print_invoice(invoice_id):
    invoice = db.session.get(SalesInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    return render_template("modules/sales/print_invoice.html", invoice=invoice)


@sales_bp.route("/payments", methods=["GET", "POST"])
@permission_required("sales.collect")
def payments():
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name.asc()).all()
    invoices = SalesInvoice.query.filter(SalesInvoice.status.in_(["approved", "paid"])).order_by(SalesInvoice.created_at.desc()).all()

    if request.method == "POST":
        try:
            invoice = db.session.get(SalesInvoice, int(request.form.get("sales_invoice_id") or 0)) if request.form.get("sales_invoice_id") else None
            customer_id = int(request.form.get("customer_id") or (invoice.customer_id if invoice else 0))
            payment = CustomerPayment(
                reference=request.form.get("reference", "").strip(),
                customer_id=customer_id,
                sales_invoice_id=invoice.id if invoice else None,
                amount=decimal(request.form.get("amount"), "0"),
                payment_method=request.form.get("payment_method", "cash"),
                notes=request.form.get("notes", "").strip() or None,
                created_by_id=get_current_user().id,
            )
            if not payment.reference:
                raise SalesError("رقم سند التحصيل مطلوب")
            db.session.add(payment)
            db.session.flush()
            SalesService.create_payment(payment, get_current_user().id)
            flash("تم تسجيل تحصيل العميل", "success")
            return redirect(url_for("sales.payments"))
        except (SalesError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    payments = CustomerPayment.query.order_by(CustomerPayment.payment_date.desc()).limit(100).all()
    return render_template("modules/sales/payments.html", customers=customers, invoices=invoices, payments=payments)


@sales_bp.route("/returns", methods=["GET", "POST"])
@permission_required("sales.return")
def returns():
    invoices = SalesInvoice.query.filter(SalesInvoice.status.in_(["approved", "paid"])).order_by(SalesInvoice.created_at.desc()).all()

    if request.method == "POST":
        try:
            invoice = db.session.get(SalesInvoice, int(request.form.get("sales_invoice_id") or 0))
            if invoice is None:
                raise SalesError("فاتورة البيع غير موجودة")

            sales_return = SalesReturn(
                reference=request.form.get("reference", "").strip(),
                sales_invoice_id=invoice.id,
                warehouse_id=int(request.form.get("warehouse_id") or invoice.warehouse_id),
                reason=request.form.get("reason", "").strip(),
                created_by_id=get_current_user().id,
            )
            db.session.add(sales_return)
            db.session.flush()

            item_ids = request.form.getlist("invoice_item_ids")
            quantities = request.form.getlist("return_quantities")
            stock_conditions = request.form.getlist("stock_conditions")
            valid_lines = 0
            for index, item_id in enumerate(item_ids):
                quantity = decimal(quantities[index] if index < len(quantities) else "0")
                if quantity is None or quantity <= 0:
                    continue
                item = db.session.get(SalesInvoiceItem, int(item_id))
                if item is None:
                    raise SalesError("صنف المرتجع غير موجود")
                db.session.add(SalesReturnLine(
                    sales_return_id=sales_return.id,
                    sales_invoice_item_id=item.id,
                    quantity=quantity,
                    unit_price=item.unit_price,
                    line_total=quantity * item.unit_price,
                    stock_condition=(stock_conditions[index] if index < len(stock_conditions) else "good"),
                ))
                valid_lines += 1

            if valid_lines == 0:
                raise SalesError("يجب إدخال كمية مرتجع فعالة")

            SalesService.approve_return(sales_return, get_current_user().id)
            flash("تم اعتماد مرتجع البيع وإعادة المخزون", "success")
            return redirect(url_for("sales.returns"))
        except (SalesError, InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    returns = SalesReturn.query.order_by(SalesReturn.created_at.desc()).limit(100).all()
    return render_template("modules/sales/returns.html", invoices=invoices, returns=returns)


@sales_bp.route("/returns/<int:return_id>")
@permission_required("sales.view")
def return_detail(return_id):
    sales_return = db.session.get(SalesReturn, return_id)
    if sales_return is None:
        flash("مرتجع البيع غير موجود", "error")
        return redirect(url_for("sales.returns"))
    return render_template("modules/sales/return_detail.html", sales_return=sales_return)


@sales_bp.route("/returns/<int:return_id>/print")
@permission_required("sales.view")
def print_return(return_id):
    sales_return = db.session.get(SalesReturn, return_id)
    if sales_return is None:
        flash("مرتجع البيع غير موجود", "error")
        return redirect(url_for("sales.returns"))
    return render_template("modules/sales/print_return.html", sales_return=sales_return)
