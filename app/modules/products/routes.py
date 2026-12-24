from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.inventory.models import StockBalance
from app.modules.products.barcode_service import bars_for_text, ensure_product_barcode
from app.modules.products.models import Product, ProductBarcode
from app.modules.products.services import ProductService
from app.modules.purchases.models import PurchaseInvoiceItem, PurchaseOrderItem


products_bp = Blueprint("products", __name__, url_prefix="/products")

@products_bp.route("", methods=["GET"])
@permission_required("products.view")
def index():
    query = Product.query.filter(Product.is_published.is_(True))
    search = request.args.get("q", "").strip()

    if search:
        like = f"%{search}%"
        query = query.outerjoin(ProductBarcode).filter(
            db.or_(
                Product.code.ilike(like),
                Product.name.ilike(like),
                ProductBarcode.barcode.ilike(like),
            )
        ).distinct()

    products = query.order_by(Product.name.asc()).all()
    purchase_data = product_purchase_data(products)
    available_quantities = product_available_quantities(products)
    warehouse_quantities = product_warehouse_quantities(products)
    return render_template(
        "modules/products/index.html",
        products=products,
        purchase_data=purchase_data,
        available_quantities=available_quantities,
        warehouse_quantities=warehouse_quantities,
        search=search,
    )


def product_available_quantities(products):
    product_ids = [product.id for product in products]
    if not product_ids:
        return {}

    return {
        product_id: quantity
        for product_id, quantity in db.session.query(
            StockBalance.product_id,
            func.coalesce(func.sum(StockBalance.available_quantity), 0),
        ).filter(
            StockBalance.product_id.in_(product_ids)
        ).group_by(StockBalance.product_id).all()
    }


def product_warehouse_quantities(products):
    product_ids = [product.id for product in products]
    if not product_ids:
        return {}

    warehouses = {}
    for balance in StockBalance.query.filter(
        StockBalance.product_id.in_(product_ids)
    ).order_by(StockBalance.warehouse_id.asc()).all():
        product_id = balance.product_id
        warehouse_id = balance.warehouse_id
        warehouse_name = balance.warehouse.name
        quantity = balance.available_quantity or Decimal("0")
        warehouses.setdefault(product_id, []).append({
            "warehouse_id": warehouse_id,
            "warehouse_name": warehouse_name,
            "quantity": quantity,
        })
    return warehouses


def product_purchase_data(products):
    product_ids = [product.id for product in products]
    if not product_ids:
        return {}

    details = {}
    latest_invoice_item_ids = db.session.query(
        func.max(PurchaseInvoiceItem.id).label("item_id")
    ).filter(
        PurchaseInvoiceItem.product_id.in_(product_ids)
    ).group_by(PurchaseInvoiceItem.product_id).subquery()
    invoice_items = PurchaseInvoiceItem.query.join(
        latest_invoice_item_ids,
        PurchaseInvoiceItem.id == latest_invoice_item_ids.c.item_id,
    ).all()
    for item in invoice_items:
        details.setdefault(item.product_id, {
            "unit_name": item.unit.name,
            "unit_cost": item.unit_cost,
        })

    missing_ids = [product_id for product_id in product_ids if product_id not in details]
    if missing_ids:
        latest_order_item_ids = db.session.query(
            func.max(PurchaseOrderItem.id).label("item_id")
        ).filter(
            PurchaseOrderItem.product_id.in_(missing_ids)
        ).group_by(PurchaseOrderItem.product_id).subquery()
        order_items = PurchaseOrderItem.query.join(
            latest_order_item_ids,
            PurchaseOrderItem.id == latest_order_item_ids.c.item_id,
        ).all()
        for item in order_items:
            details.setdefault(item.product_id, {
                "unit_name": item.unit.name,
                "unit_cost": item.unit_cost,
            })

    for product in products:
        if product.id not in details:
            details[product.id] = {
                "unit_name": product.base_unit.name,
                "unit_cost": product.cost_price,
            }
    return details


@products_bp.route("/new", methods=["GET", "POST"])
@permission_required("purchases.create")
def create():
    flash("إضافة المنتجات تتم من خلال طلب أو فاتورة شراء فقط", "info")
    return redirect(url_for("purchases.create_order"))


@products_bp.route("/<int:product_id>")
@permission_required("products.view")
def detail(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)
    purchase_data = product_purchase_data([product])[product.id]
    warehouse_quantities = product_warehouse_quantities([product]).get(product.id, [])
    return render_template(
        "modules/products/detail.html",
        product=product,
        purchase_data=purchase_data,
        warehouse_quantities=warehouse_quantities,
    )


@products_bp.route("/<int:product_id>/edit", methods=["GET", "POST"])
@permission_required("products.edit")
def edit(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)

    if request.method == "POST":
        try:
            ProductService.update_product(product, request.form)
            flash("تم حفظ بيانات المنتج", "success")
            return redirect(url_for("products.detail", product_id=product.id))
        except (ValueError, TypeError) as error:
            flash(str(error), "error")

    purchase_data = product_purchase_data([product])[product.id]
    available_quantity = product_available_quantities([product]).get(product.id, 0)
    return render_template(
        "modules/products/form.html",
        product=product,
        purchase_data=purchase_data,
        available_quantity=available_quantity,
    )


@products_bp.route("/<int:product_id>/toggle", methods=["POST"])
@permission_required("products.delete")
def toggle(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)
    ProductService.set_active(product, not product.is_active)
    flash("تم تغيير حالة المنتج", "success")
    return redirect(url_for("products.detail", product_id=product.id))


@products_bp.route("/barcodes/<int:barcode_id>/print")
@permission_required("products.view")
def print_barcode(barcode_id):
    barcode = db.session.get(ProductBarcode, barcode_id)
    if barcode is None:
        abort(404)
    return render_template(
        "modules/products/print_label.html",
        barcode=barcode,
        bars=bars_for_text(barcode.barcode),
        quantity=1,
    )


@products_bp.route("/<int:product_id>/print-barcodes")
@permission_required("products.view")
def print_product_barcodes(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)

    quantity_mode = request.args.get("quantity", "one")
    if quantity_mode == "one":
        quantity = 1
    elif quantity_mode == "available":
        available_quantity = product_available_quantities([product]).get(
            product.id,
            Decimal("0"),
        )
        if available_quantity <= 0:
            flash("لا توجد كمية متاحة لطباعة ملصقات المنتج", "error")
            return redirect(url_for("products.index"))
        if available_quantity != available_quantity.to_integral_value():
            flash("الكمية المتاحة كسرية ولا يمكن تحويلها إلى عدد ملصقات صحيح", "error")
            return redirect(url_for("products.index"))
        quantity = int(available_quantity)
    elif quantity_mode == "custom":
        try:
            quantity = int(request.args.get("count", ""))
        except ValueError:
            abort(400, description="عدد الملصقات يجب أن يكون عددًا صحيحًا")
        if quantity < 1:
            abort(400, description="عدد الملصقات يجب أن يكون أكبر من صفر")
        available_quantity = product_available_quantities([product]).get(
            product.id,
            Decimal("0"),
        )
        if quantity > available_quantity:
            abort(400, description="عدد الملصقات لا يمكن أن يتجاوز الكمية المتاحة")
    else:
        abort(400, description="نوع كمية الطباعة غير صالح")

    barcode, changed = ensure_product_barcode(product, product.base_unit_id)
    if changed:
        db.session.commit()

    return render_template(
        "modules/products/print_label.html",
        barcode=barcode,
        bars=bars_for_text(barcode.barcode),
        quantity=quantity,
    )
