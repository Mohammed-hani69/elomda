from decimal import Decimal
from datetime import datetime
from uuid import uuid4

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.accounting.services import AccountingError
from app.modules.branches.models import Warehouse
from app.modules.customers.models import Customer
from app.modules.customers.services import normalize_customer_name
from app.modules.inventory.models import StockBalance
from app.modules.inventory.services import InventoryError, InventoryService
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
from app.numbers import format_integer_number, format_number
from app.document_rules import DocumentRules


sales_bp = Blueprint("sales", __name__, url_prefix="/sales")


def resolve_invoice_customer(request_customer_id, request_customer_name):
    customer_id = int(request_customer_id or 0)
    customer_name = " ".join((request_customer_name or "").split())

    if customer_id:
        customer = db.session.get(Customer, customer_id)
        if customer is None or not customer.is_active:
            raise SalesError("العميل المحدد غير صالح")
        return customer

    if not customer_name:
        customer = Customer.query.filter(
            Customer.is_walk_in.is_(True),
            Customer.normalized_name == "عميل عادي",
            Customer.is_active.is_(True),
        ).first()
        if customer is not None:
            return customer
        customer = Customer.query.filter(
            Customer.is_walk_in.is_(True),
            Customer.name.ilike("عميل عادي"),
            Customer.is_active.is_(True),
        ).first()
        if customer is not None:
            customer.normalized_name = "عميل عادي"
            return customer
        customer_name = "عميل عادي"

    normalized_name = normalize_customer_name(customer_name)
    customer = Customer.query.filter(
        Customer.is_walk_in.is_(True),
        Customer.normalized_name == normalized_name,
        Customer.is_active.is_(True),
    ).first()
    if customer is None:
        customer = Customer.query.filter(
            Customer.is_walk_in.is_(True),
            Customer.name.ilike(customer_name),
            Customer.is_active.is_(True),
        ).first()
    if customer is None:
        for candidate in Customer.query.filter(
            Customer.is_walk_in.is_(True),
            Customer.is_active.is_(True),
        ).all():
            if normalize_customer_name(candidate.name) == normalized_name:
                customer = candidate
                break
    if customer is not None:
        if not customer.normalized_name:
            customer.normalized_name = normalized_name
        return customer

    customer = Customer(
        code=f"TMP-{uuid4().hex}",
        name=customer_name,
        normalized_name=normalized_name,
        customer_type="individual",
        is_active=True,
        is_walk_in=True,
    )
    db.session.add(customer)
    db.session.flush()

    sequence = customer.id
    while True:
        code = f"WALK-{sequence:05d}"
        if not Customer.query.filter_by(code=code).first():
            customer.code = code
            break
        sequence += 1
    return customer


@sales_bp.route("/customers/search")
@permission_required("sales.create")
def invoice_customer_search():
    search = request.args.get("q", "").strip()
    if len(search) < 2:
        return jsonify(customers=[])

    pattern = f"%{search}%"
    customers = Customer.query.filter(
        Customer.is_walk_in.is_(False),
        Customer.is_active.is_(True),
        db.or_(
            Customer.name.ilike(pattern),
            Customer.code.ilike(pattern),
            Customer.company_name.ilike(pattern),
            Customer.phone.ilike(pattern),
        ),
    ).order_by(Customer.name.asc()).limit(12).all()

    return jsonify(customers=[
        {
            "id": customer.id,
            "name": customer.name,
            "code": customer.code,
            "company_name": customer.company_name or "",
        }
        for customer in customers
    ])


def sales_order_remaining_quantity(order_item, excluding_invoice_id=None):
    query = db.session.query(
        func.coalesce(func.sum(SalesInvoiceItem.quantity), 0)
    ).join(SalesInvoice).filter(
        SalesInvoiceItem.sales_order_item_id == order_item.id,
        SalesInvoice.status.in_(("draft", "approved", "paid")),
    )
    if excluding_invoice_id:
        query = query.filter(SalesInvoiceItem.sales_invoice_id != excluding_invoice_id)
    linked_quantity = query.scalar()
    return order_item.quantity - order_item.invoiced_quantity - linked_quantity


def next_invoice_reference(invoice_id=None):
    if invoice_id is None:
        latest_invoice = SalesInvoice.query.order_by(SalesInvoice.id.desc()).first()
        invoice_id = latest_invoice.id + 1 if latest_invoice else 1
    return f"INV-{datetime.now().strftime('%Y%m%d')}-{invoice_id:06d}"


def next_quotation_reference(quotation_id=None):
    if quotation_id is None:
        latest_quotation = Quotation.query.order_by(Quotation.id.desc()).first()
        quotation_id = latest_quotation.id + 1 if latest_quotation else 1
    return f"QUO-{datetime.now().strftime('%Y%m%d')}-{quotation_id:06d}"


def is_system_admin(user):
    return any(role.is_active and role.code == "admin" for role in user.roles)


def decimal(value, default="0"):
    return DocumentRules.parse_decimal(value, default)


def invoice_whole_number(value, field_name, default="0"):
    try:
        return DocumentRules.validate_whole_number(value, field_name, default)
    except ValueError as error:
        raise SalesError(str(error))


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


@sales_bp.route("/quotations/<int:quotation_id>/edit", methods=["GET", "POST"])
@sales_bp.route("/quotations/new", methods=["GET", "POST"])
@permission_required("sales.create")
def create_quotation(quotation_id=None):
    quotation = db.session.get(Quotation, quotation_id) if quotation_id else None
    if quotation_id and quotation is None:
        flash("عرض السعر غير موجود", "error")
        return redirect(url_for("sales.quotations"))
    if quotation is not None and quotation.status != "draft":
        flash("لا يمكن تعديل عرض سعر تم تحويله لأمر بيع", "error")
        return redirect(url_for("customers.detail", customer_id=quotation.customer_id))

    return_customer_id = request.args.get("customer_id", type=int)
    if request.method == "POST":
        return_customer_id = request.form.get("return_customer_id", type=int) or return_customer_id
    selected_customer_id = (
        request.form.get("customer_id", type=int)
        if request.method == "POST"
        else quotation.customer_id if quotation else return_customer_id
    )
    selected_warehouse_id = (
        int(request.form.get("warehouse_id") or 0)
        if request.method == "POST"
        else quotation.warehouse_id if quotation else None
    )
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

            quotation_customer = resolve_invoice_customer(
                request.form.get("customer_id"),
                request.form.get("customer_search_display"),
            )
            quotation_walk_in_name = (
                request.form.get("customer_search_display", "").strip()
                if quotation_customer.is_walk_in
                else None
            )

            if quotation is None:
                quotation = Quotation(
                    reference=f"TMP-{uuid4().hex}",
                    customer_id=quotation_customer.id,
                    warehouse_id=int(request.form.get("warehouse_id") or 0),
                    discount_amount=decimal(request.form.get("discount_amount"), "0"),
                    tax_amount=decimal(request.form.get("tax_amount"), "0"),
                    walk_in_name=quotation_walk_in_name,
                    created_by_id=get_current_user().id,
                )
                db.session.add(quotation)
                db.session.flush()
                quotation.reference = next_quotation_reference(quotation.id)
                suffix = 1
                while Quotation.query.filter(
                    Quotation.id != quotation.id,
                    Quotation.reference == quotation.reference,
                ).first():
                    quotation.reference = f"{next_quotation_reference(quotation.id)}-{suffix}"
                    suffix += 1
            else:
                for item in quotation.items:
                    db.session.delete(item)
                db.session.flush()
                quotation.customer_id = quotation_customer.id
                quotation.walk_in_name = quotation_walk_in_name
                quotation.warehouse_id = int(request.form.get("warehouse_id") or 0)
                quotation.discount_amount = decimal(request.form.get("discount_amount"), "0")
                quotation.tax_amount = decimal(request.form.get("tax_amount"), "0")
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
            if return_customer_id == quotation.customer_id:
                return redirect(url_for("customers.detail", customer_id=quotation.customer_id))
            return redirect(url_for("sales.quotations"))
        except (SalesError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    initial_lines = []
    if quotation is not None:
        initial_lines = [
            {
                "product_id": item.product_id,
                "product_name": item.product.name,
                "code": item.product.code,
                "unit_id": item.unit_id,
                "quantity": str(item.quantity),
                "unit_price": str(item.unit_price),
                "discount": str(item.discount_amount),
                "tax": str(item.tax_amount),
                "units": [
                    {
                        "unit_id": product_unit.unit_id,
                        "unit_name": product_unit.unit.name,
                        "sale_price": format_integer_number(
                            item.product.sale_price * product_unit.conversion_factor
                        ),
                    }
                    for product_unit in item.product.product_units
                    if product_unit.is_sale_unit
                ],
            }
            for item in quotation.items
        ]

    return render_template(
        "modules/sales/invoice_form.html",
        customers=customers,
        warehouses=warehouses,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        invoice_reference=quotation.reference if quotation else next_quotation_reference(),
        selected_customer_id=selected_customer_id,
        selected_warehouse_id=selected_warehouse_id,
        return_customer_id=return_customer_id,
        show_profit_preview=False,
        is_quotation=True,
        quotation=quotation,
        initial_lines=initial_lines,
    )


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


@sales_bp.route("/quotations/<int:quotation_id>/delete", methods=["POST"])
@permission_required("sales.create")
def delete_quotation(quotation_id):
    quotation = db.session.get(Quotation, quotation_id)
    if quotation is None:
        flash("عرض السعر غير موجود", "error")
        return redirect(url_for("sales.quotations"))
    if quotation.status != "draft" or SalesOrder.query.filter_by(quotation_id=quotation.id).first():
        flash("لا يمكن حذف عرض سعر تم تحويله لأمر بيع", "error")
        return redirect(url_for("customers.detail", customer_id=quotation.customer_id))

    customer_id = quotation.customer_id
    for item in quotation.items:
        db.session.delete(item)
    db.session.delete(quotation)
    db.session.commit()
    flash("تم حذف عرض السعر", "success")
    return redirect(url_for("customers.detail", customer_id=customer_id))


@sales_bp.route("/quotations/<int:quotation_id>/print")
@permission_required("sales.view")
def print_quotation(quotation_id):
    quotation = db.session.get(Quotation, quotation_id)
    if quotation is None:
        flash("عرض السعر غير موجود", "error")
        return redirect(url_for("sales.quotations"))
    return render_template("modules/sales/print_quotation.html", quotation=quotation)


@sales_bp.route("/orders", methods=["GET"])
@permission_required("sales.view")
def orders():
    orders = SalesOrder.query.order_by(SalesOrder.created_at.desc()).all()
    return render_template("modules/sales/orders.html", orders=orders)


@sales_bp.route("/orders/<int:order_id>/to-invoice", methods=["POST"])
@permission_required("sales.create")
def order_to_invoice(order_id):
    order = SalesOrder.query.filter(SalesOrder.id == order_id).with_for_update().first()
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
        for item in SalesOrderItem.query.filter_by(sales_order_id=order.id).with_for_update().all():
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


@sales_bp.route("/invoices/<int:invoice_id>/edit", methods=["GET", "POST"])
@sales_bp.route("/invoices/new", methods=["GET", "POST"])
@permission_required("sales.create")
def create_invoice(invoice_id=None):
    invoice = db.session.get(SalesInvoice, invoice_id) if invoice_id else None
    if invoice_id and invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    if invoice is not None and invoice.status != "draft":
        flash("يمكن تعديل فواتير البيع المسودة فقط", "error")
        return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))
    customers = Customer.query.filter_by(is_active=True).order_by(Customer.name.asc()).all()
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()
    submitted_lines = []
    field_errors = {}
    submitted_customer_name = request.form.get("customer_search_display", "").strip() if request.method == "POST" else ""
    submitted_customer_id = int(request.form.get("customer_id") or 0) if request.method == "POST" else None
    submitted_warehouse_id = int(request.form.get("warehouse_id") or 0) if request.method == "POST" else None

    if request.method == "POST":
        try:
            lines = line_items()
            if not lines:
                raise SalesError("يجب إضافة صنف واحد على الأقل")

            payment_type = request.form.get("payment_type", "credit")
            if payment_type not in {"cash", "credit", "partial"}:
                raise SalesError("نوع الدفع غير صحيح")
            paid_amount = invoice_whole_number(request.form.get("paid_amount"), "المدفوع")
            if payment_type == "partial" and paid_amount < 0:
                raise SalesError("قيمة المدفوع غير صحيحة")
            discount_amount = invoice_whole_number(
                request.form.get("discount_amount"), "خصم الفاتورة"
            )
            tax_amount = invoice_whole_number(
                request.form.get("tax_amount"), "ضريبة الفاتورة"
            )
            if discount_amount < 0 or tax_amount < 0:
                raise SalesError("الخصم والضريبة لا يمكن أن يكونا سالبين")

            invoice_customer = resolve_invoice_customer(
                request.form.get("customer_id"),
                request.form.get("customer_search_name")
                or request.form.get("customer_search_display"),
            )
            if invoice_customer.is_walk_in and payment_type != "cash":
                raise SalesError("العميل العادي يقبل الدفع النقدي فقط")

            if invoice_customer.is_walk_in:
                walk_in_display_name = (
                    request.form.get("customer_search_name")
                    or request.form.get("customer_search_display")
                    or invoice_customer.name
                ).strip()
            else:
                walk_in_display_name = None

            if invoice is None:
                invoice = SalesInvoice(
                    reference=f"TMP-{uuid4().hex}",
                    customer_id=invoice_customer.id,
                    warehouse_id=int(request.form.get("warehouse_id") or 0),
                    payment_type=payment_type,
                    discount_amount=discount_amount,
                    tax_amount=tax_amount,
                    paid_amount=Decimal("0"),
                    walk_in_name=walk_in_display_name,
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
            else:
                if invoice.sales_order_id:
                    SalesOrder.query.filter(
                        SalesOrder.id == invoice.sales_order_id
                    ).with_for_update().first()
                    SalesOrderItem.query.filter_by(
                        sales_order_id=invoice.sales_order_id
                    ).with_for_update().all()
                for item in invoice.items:
                    db.session.delete(item)
                db.session.flush()
                db.session.expire(invoice, ["items"])
                invoice.stock_version += 1

            invoice.customer_id = invoice_customer.id
            invoice.walk_in_name = walk_in_display_name
            invoice.warehouse_id = int(request.form.get("warehouse_id") or 0)
            invoice.payment_type = payment_type
            invoice.discount_amount = discount_amount
            invoice.tax_amount = tax_amount
            invoice.cashbox_id = None
            invoice.bank_account_id = None
            invoice.wallet_account_id = None
            invoice.payment_method = None

            subtotal = Decimal("0")
            cost_total = Decimal("0")
            order_items_by_product_unit = {}
            matched_order_item_ids = set()
            if invoice.sales_order_id:
                sales_order = invoice.sales_order
                if (
                    sales_order is None
                    or sales_order.customer_id != invoice.customer_id
                    or sales_order.warehouse_id != invoice.warehouse_id
                ):
                    raise SalesError("يجب أن يطابق العميل والمخزن أمر البيع المرتبط بالفاتورة")
                for order_item in sales_order.items:
                    order_items_by_product_unit.setdefault(
                        (order_item.product_id, order_item.unit_id),
                        [],
                    ).append(order_item)

            for line in lines:
                for field, label in (
                    ("quantity", "الكمية"),
                    ("unit_price", "سعر الوحدة"),
                    ("discount", "خصم الصنف"),
                    ("tax", "ضريبة الصنف"),
                ):
                    value = line[field]
                    if value is None or value != value.to_integral_value():
                        raise SalesError(f"{label} يجب أن يكون رقمًا صحيحًا بدون كسور")
                if line["quantity"] <= 0 or line["unit_price"] < 0:
                    raise SalesError("تحقق من كميات وأسعار الأصناف")
                if line["discount"] < 0 or line["tax"] < 0:
                    raise SalesError("خصم وضريبة الصنف لا يمكن أن يكونا سالبين")
                product = db.session.get(Product, line["product_id"])
                product_unit = ProductUnit.query.filter_by(
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    is_sale_unit=True,
                ).first()
                if product is None or not product.is_active or not product.is_published or product_unit is None:
                    raise SalesError("المنتج أو وحدة البيع غير صالحة")
                sales_order_item = None
                if invoice.sales_order_id:
                    for candidate in order_items_by_product_unit.get(
                        (line["product_id"], line["unit_id"]),
                        [],
                    ):
                        if candidate.id in matched_order_item_ids:
                            continue
                        remaining = sales_order_remaining_quantity(candidate, invoice.id)
                        if line["quantity"] <= remaining:
                            sales_order_item = candidate
                            matched_order_item_ids.add(candidate.id)
                            break
                    if sales_order_item is None:
                        raise SalesError("أحد أصناف الفاتورة لا يطابق كمية متبقية في أمر البيع")
                line_total = line["quantity"] * line["unit_price"] - (line["discount"] or 0) + (line["tax"] or 0)
                base_quantity = InventoryService.get_base_quantity(
                    line["product_id"],
                    line["unit_id"],
                    line["quantity"],
                )
                stock_balance = StockBalance.query.filter_by(
                    product_id=line["product_id"],
                    warehouse_id=int(request.form.get("warehouse_id") or 0),
                ).first()
                available_quantity = stock_balance.available_quantity if stock_balance else Decimal("0")
                if available_quantity < base_quantity:
                    raise SalesError(f"الكمية المطلوبة غير متاحة للمنتج: {product.name}")
                unit_cost = product.cost_price or Decimal("0")
                line_cost = base_quantity * unit_cost
                db.session.add(SalesInvoiceItem(
                    sales_invoice_id=invoice.id,
                    sales_order_item_id=sales_order_item.id if sales_order_item else None,
                    product_id=line["product_id"],
                    unit_id=line["unit_id"],
                    quantity=line["quantity"],
                    unit_price=line["unit_price"],
                    unit_cost=unit_cost,
                    discount_amount=line["discount"] or 0,
                    tax_amount=line["tax"] or 0,
                    line_total=line_total,
                    cost_total=line_cost,
                ))
                subtotal += line_total
                cost_total += line_cost

            invoice.subtotal = subtotal
            invoice.total_amount = subtotal - (invoice.discount_amount or 0) + (invoice.tax_amount or 0)
            if invoice.total_amount < 0:
                raise SalesError("إجمالي الفاتورة لا يمكن أن يكون سالبًا")
            invoice.cost_total = cost_total
            invoice.gross_profit = invoice.total_amount - cost_total
            invoice.paid_amount = (
                invoice.total_amount if payment_type == "cash"
                else paid_amount if payment_type == "partial"
                else Decimal("0")
            )
            if invoice.paid_amount is None or invoice.paid_amount < 0:
                raise SalesError("قيمة المدفوع غير صحيحة")
            if invoice.payment_type == "cash" and invoice.paid_amount < invoice.total_amount:
                raise SalesError("دفعة الفاتورة النقدية يجب أن تساوي الإجمالي")
            if invoice.paid_amount > invoice.total_amount:
                raise SalesError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")
            if invoice.paid_amount > 0:
                destination_fields = TreasuryService.destination_fields(request.form.get("destination"))
                for field, value in destination_fields.items():
                    setattr(invoice, field, value)
                invoice.payment_method = TreasuryService.validate_payment_method(
                    request.form.get("payment_method")
                )
            db.session.commit()
            flash("تم حفظ تعديلات فاتورة البيع" if invoice_id else "تم إنشاء فاتورة البيع وخصم الكميات من المخزن", "success")
            return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))
        except (SalesError, TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            message = str(error)
            flash(message, "error")

            field_errors = {}
            if "عميل" in message:
                field_errors["customer"] = message
            if "مخزن" in message:
                field_errors["warehouse"] = message
            if any(word in message for word in ("الكمية", "السعر", "الخصم", "الضريبة", "المنتج", "الوحدة", "الأصناف")):
                field_errors["lines"] = message

            submitted_customer_name = (
                request.form.get("customer_search_display", "").strip()
                or request.form.get("customer_search_name", "").strip()
            )
            submitted_customer_id = int(request.form.get("customer_id") or 0)
            submitted_warehouse_id = int(request.form.get("warehouse_id") or 0)

            submitted_lines = []
            for line in line_items():
                product = db.session.get(Product, line["product_id"])
                if product is None:
                    continue
                units = [
                    {
                        "unit_id": product_unit.unit_id,
                        "unit_name": product_unit.unit.name,
                        "sale_price": format_integer_number(
                            product.sale_price * product_unit.conversion_factor
                        ),
                    }
                    for product_unit in product.product_units
                    if product_unit.is_sale_unit
                ]
                submitted_lines.append({
                    "product_id": product.id,
                    "product_name": product.name,
                    "code": product.code,
                    "unit_id": line["unit_id"],
                    "quantity": request.form.getlist("quantities")[len(submitted_lines)] if len(submitted_lines) < len(request.form.getlist("quantities")) else "",
                    "unit_price": request.form.getlist("unit_prices")[len(submitted_lines)] if len(submitted_lines) < len(request.form.getlist("unit_prices")) else "",
                    "discount": request.form.getlist("discounts")[len(submitted_lines)] if len(submitted_lines) < len(request.form.getlist("discounts")) else "0",
                    "tax": request.form.getlist("taxes")[len(submitted_lines)] if len(submitted_lines) < len(request.form.getlist("taxes")) else "0",
                    "units": units,
                })

            if invoice_id:
                invoice = db.session.get(SalesInvoice, invoice_id)
            else:
                invoice = None
            initial_lines = submitted_lines

    selected_destination = ""
    initial_lines = []
    if invoice is not None:
        if invoice.cashbox_id:
            selected_destination = f"cashbox:{invoice.cashbox_id}"
        elif invoice.bank_account_id:
            selected_destination = f"bank:{invoice.bank_account_id}"
        elif invoice.wallet_account_id:
            selected_destination = f"wallet:{invoice.wallet_account_id}"

        if submitted_lines:
            initial_lines = submitted_lines
        else:
            initial_lines = [
                {
                    "product_id": item.product_id,
                    "product_name": item.product.name,
                    "code": item.product.code,
                    "unit_id": item.unit_id,
                    "quantity": str(format_integer_number(item.quantity)),
                    "unit_price": str(format_integer_number(item.unit_price)),
                    "discount": str(format_integer_number(item.discount_amount)),
                    "tax": str(format_integer_number(item.tax_amount)),
                    "units": [
                        {
                            "unit_id": product_unit.unit_id,
                            "unit_name": product_unit.unit.name,
                            "sale_price": format_integer_number(
                                item.product.sale_price * product_unit.conversion_factor
                            ),
                        }
                        for product_unit in item.product.product_units
                        if product_unit.is_sale_unit
                    ],
                }
                for item in invoice.items
            ]
    elif submitted_lines:
        initial_lines = submitted_lines

    return render_template(
        "modules/sales/invoice_form.html",
        customers=customers,
        warehouses=warehouses,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        invoice_reference=invoice.reference if invoice else next_invoice_reference(),
        invoice=invoice,
        quotation=None,
        initial_lines=initial_lines,
        selected_customer_id=(
            submitted_customer_id
            if request.method == "POST"
            else invoice.customer_id if invoice is not None else None
        ),
        selected_customer_name=(
            submitted_customer_name
            or (invoice.customer.name if invoice is not None and invoice.customer is not None else "")
        ),
        selected_warehouse_id=(
            submitted_warehouse_id
            if request.method == "POST"
            else invoice.warehouse_id if invoice else None
        ),
        selected_destination=selected_destination,
        show_profit_preview=is_system_admin(get_current_user()),
        field_errors=field_errors,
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
        Product.is_published.is_(True),
        Product.product_units.any(ProductUnit.is_sale_unit.is_(True)),
        db.or_(
            Product.name.ilike(pattern),
            Product.code.ilike(pattern),
            db.and_(ProductBarcode.is_active.is_(True), ProductBarcode.barcode.ilike(pattern)),
        ),
    ).distinct().order_by(Product.name.asc()).limit(12).all()

    show_costs = is_system_admin(get_current_user())
    return jsonify(products=[
        {
            "product_id": product.id,
            "product_name": product.name,
            "code": product.code,
            "units": [
                {
                    "unit_id": product_unit.unit_id,
                    "unit_name": product_unit.unit.name,
                    "sale_price": format_integer_number(
                        product.sale_price * product_unit.conversion_factor
                    ),
                    **({
                        "unit_cost": format_number(product.cost_price * product_unit.conversion_factor),
                    } if show_costs else {}),
                }
                for product_unit in product.product_units
                if product_unit.is_sale_unit
            ],
        }
        for product in products
    ])


@sales_bp.route("/invoices/stock-check")
@permission_required("sales.create")
def invoice_stock_check():
    product_id = int(request.args.get("product_id") or 0)
    unit_id = int(request.args.get("unit_id") or 0)
    warehouse_id = int(request.args.get("warehouse_id") or 0)
    quantity = Decimal(request.args.get("quantity") or "0")

    if not product_id or not unit_id or not warehouse_id:
        return jsonify(error="اختر المنتج والوحدة والمخزن أولًا", available=0), 400

    try:
        base_quantity = InventoryService.get_base_quantity(product_id, unit_id, quantity)
    except InventoryError as error:
        return jsonify(error=str(error), available=0), 400

    balance = StockBalance.query.filter_by(
        product_id=product_id,
        warehouse_id=warehouse_id,
    ).first()
    available = balance.available_quantity if balance else Decimal("0")
    available_in_requested_unit = available

    product_unit = ProductUnit.query.filter_by(product_id=product_id, unit_id=unit_id).first()
    if product_unit:
        available_in_requested_unit = available / product_unit.conversion_factor

    sufficient = available >= base_quantity
    return jsonify(
        available=format_number(available_in_requested_unit),
        available_base=format_number(available),
        requested=format_number(quantity),
        sufficient=sufficient,
        error=("الكمية المطلوبة غير متاحة في المخزن المحدد" if not sufficient else ""),
    )


@sales_bp.route("/invoices/product-by-barcode")
@permission_required("sales.create")
def invoice_product_by_barcode():
    barcode_value = request.args.get("barcode", "").strip()
    if not barcode_value:
        return jsonify(error="أدخل الباركود أولًا"), 400

    barcode = ProductBarcode.query.filter_by(barcode=barcode_value, is_active=True).first()
    if (
        barcode is None
        or not barcode.product.is_active
        or not barcode.product.is_published
    ):
        return jsonify(error="لم يتم العثور على منتج نشط بهذا الباركود"), 404

    product_unit = ProductUnit.query.filter_by(
        product_id=barcode.product_id,
        unit_id=barcode.unit_id,
        is_sale_unit=True,
    ).first()
    if product_unit is None:
        return jsonify(error="وحدة هذا الباركود غير مفعّلة للبيع"), 422

    result = dict(
        product_id=barcode.product_id,
        product_name=barcode.product.name,
        sale_price=format_integer_number(
            barcode.product.sale_price * product_unit.conversion_factor
        ),
        unit_id=product_unit.unit_id,
        unit_name=product_unit.unit.name,
        barcode=barcode.barcode,
    )
    if is_system_admin(get_current_user()):
        result["unit_cost"] = format_number(
            barcode.product.cost_price * product_unit.conversion_factor
        )
    return jsonify(result)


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
    invoice = SalesInvoice.query.filter(SalesInvoice.id == invoice_id).with_for_update().first()
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    try:
        if invoice.sales_order_id:
            SalesOrder.query.filter(
                SalesOrder.id == invoice.sales_order_id
            ).with_for_update().first()
            SalesOrderItem.query.filter_by(
                sales_order_id=invoice.sales_order_id
            ).with_for_update().all()
        SalesService.approve_invoice(invoice, get_current_user().id, commit=False)
        db.session.commit()
        flash("تم اعتماد الفاتورة وتأكيد أثرها على المخزون والحسابات", "success")
    except (SalesError, InventoryError, TreasuryError, AccountingError, ValueError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))


@sales_bp.route("/invoices/<int:invoice_id>/cancel", methods=["POST"])
@permission_required("sales.cancel")
def cancel_invoice(invoice_id):
    invoice = SalesInvoice.query.filter(SalesInvoice.id == invoice_id).with_for_update().first()
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    try:
        if invoice.sales_order_id:
            SalesOrder.query.filter(
                SalesOrder.id == invoice.sales_order_id
            ).with_for_update().first()
            SalesOrderItem.query.filter_by(
                sales_order_id=invoice.sales_order_id
            ).with_for_update().all()
        SalesService.cancel_invoice(invoice, get_current_user().id, request.form.get("reason", "إلغاء فاتورة بيع").strip(), commit=False)
        db.session.commit()
        flash("تم إلغاء الفاتورة بحركات عكسية", "success")
    except (SalesError, InventoryError, TreasuryError, AccountingError, ValueError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))


@sales_bp.route("/invoices/<int:invoice_id>/delete", methods=["POST"])
@permission_required("sales.create")
def delete_invoice(invoice_id):
    invoice = db.session.get(SalesInvoice, invoice_id)
    if invoice is None:
        flash("فاتورة البيع غير موجودة", "error")
        return redirect(url_for("sales.invoices"))
    try:
        SalesService.delete_draft_invoice(invoice, get_current_user().id)
        flash("تم حذف مسودة فاتورة البيع وإرجاع الكمية للمخزن", "success")
    except (SalesError, InventoryError) as error:
        db.session.rollback()
        flash(str(error), "error")
        return redirect(url_for("sales.invoice_detail", invoice_id=invoice.id))
    return redirect(url_for("sales.invoices"))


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
