from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Warehouse
from app.modules.inventory.models import (
    DamagedStock,
    OpeningBalance,
    StockAdjustment,
    StockMovement,
    Stocktake,
    StockTransfer,
)
from app.modules.inventory.services import InventoryError, InventoryService
from app.modules.products.models import Product


inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


def line_items():
    product_ids = request.form.getlist("product_ids")
    unit_ids = request.form.getlist("unit_ids")
    quantities = request.form.getlist("quantities")
    deltas = request.form.getlist("quantity_deltas")
    counted = request.form.getlist("counted_quantities")

    lines = []
    for index, product_id in enumerate(product_ids):
        if not product_id:
            continue
        line = {
            "product_id": int(product_id),
            "unit_id": int(unit_ids[index]) if index < len(unit_ids) else None,
            "quantity": quantities[index] if index < len(quantities) else "0",
            "quantity_delta": deltas[index] if index < len(deltas) else "0",
            "counted_quantity": counted[index] if index < len(counted) else "0",
        }
        lines.append(line)
    return lines


@inventory_bp.route("/balances", methods=["GET"])
@permission_required("inventory.view")
def balances():
    warehouse_id = request.args.get("warehouse_id", type=int)
    return redirect(url_for("warehouses.index", warehouse_id=warehouse_id) if warehouse_id else url_for("warehouses.index"))


@inventory_bp.route("/movements", methods=["GET"])
@permission_required("inventory.view")
def movements():
    warehouse_id = request.args.get("warehouse_id", type=int)
    product_id = request.args.get("product_id", type=int)
    query = StockMovement.query
    if warehouse_id:
        query = query.filter_by(warehouse_id=warehouse_id)
    if product_id:
        query = query.filter_by(product_id=product_id)
    movements = query.order_by(StockMovement.created_at.desc()).limit(500).all()
    warehouses = Warehouse.query.filter_by(is_active=True).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    return render_template("modules/inventory/movements.html", movements=movements, warehouses=warehouses, products=products, selected_warehouse_id=warehouse_id, selected_product_id=product_id)


@inventory_bp.route("/transfers", methods=["GET", "POST"])
@permission_required("inventory.transfer")
def transfers():
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            user = get_current_user()
            document = InventoryService.create_transfer(
                request.form.get("reference", "").strip(),
                int(request.form.get("from_warehouse_id") or 0),
                int(request.form.get("to_warehouse_id") or 0),
                line_items(),
                user.id,
            )
            db.session.commit()
            flash("تم تسجيل التحويل بين المخازن", "success")
            return redirect(url_for("inventory.transfers"))
        except (InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    transfers = StockTransfer.query.order_by(StockTransfer.created_at.desc()).limit(100).all()
    return render_template("modules/inventory/transfers.html", warehouses=warehouses, products=products, transfers=transfers)


@inventory_bp.route("/openings", methods=["GET", "POST"])
@permission_required("inventory.opening")
def openings():
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            user = get_current_user()
            document = InventoryService.create_opening_balance(
                request.form.get("reference", "").strip(),
                int(request.form.get("warehouse_id") or 0),
                line_items(),
                user.id,
            )
            db.session.commit()
            flash("تم تسجيل الرصيد الافتتاحي", "success")
            return redirect(url_for("inventory.openings"))
        except (InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    openings = OpeningBalance.query.order_by(OpeningBalance.created_at.desc()).limit(100).all()
    return render_template("modules/inventory/openings.html", warehouses=warehouses, products=products, openings=openings)


@inventory_bp.route("/adjustments", methods=["GET", "POST"])
@permission_required("inventory.adjust")
def adjustments():
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            user = get_current_user()
            document = InventoryService.create_adjustment(
                request.form.get("reference", "").strip(),
                int(request.form.get("warehouse_id") or 0),
                request.form.get("reason", "").strip(),
                line_items(),
                user.id,
            )
            db.session.commit()
            flash("تم تسجيل تسوية المخزون", "success")
            return redirect(url_for("inventory.adjustments"))
        except (InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    adjustments = StockAdjustment.query.order_by(StockAdjustment.created_at.desc()).limit(100).all()
    return render_template("modules/inventory/adjustments.html", warehouses=warehouses, products=products, adjustments=adjustments)


@inventory_bp.route("/stocktake", methods=["GET", "POST"])
@permission_required("inventory.stocktake")
def stocktake():
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            user = get_current_user()
            document = InventoryService.create_stocktake(
                request.form.get("reference", "").strip(),
                int(request.form.get("warehouse_id") or 0),
                line_items(),
                user.id,
            )
            db.session.commit()
            flash("تم اعتماد الجرد وتسجيل فروق المخزون", "success")
            return redirect(url_for("inventory.stocktake"))
        except (InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    stocktakes = Stocktake.query.order_by(Stocktake.created_at.desc()).limit(100).all()
    return render_template("modules/inventory/stocktake.html", warehouses=warehouses, products=products, stocktakes=stocktakes)


@inventory_bp.route("/damaged", methods=["GET", "POST"])
@permission_required("inventory.damaged")
def damaged():
    warehouses = Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()

    if request.method == "POST":
        try:
            user = get_current_user()
            document = InventoryService.create_damaged_stock(
                request.form.get("reference", "").strip(),
                int(request.form.get("warehouse_id") or 0),
                int(request.form.get("product_id") or 0),
                int(request.form.get("unit_id") or 0),
                request.form.get("quantity", "0"),
                request.form.get("reason", "").strip(),
                user.id,
            )
            db.session.commit()
            flash("تم تسجيل مخزون تالف", "success")
            return redirect(url_for("inventory.damaged"))
        except (InventoryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    damaged = DamagedStock.query.order_by(DamagedStock.created_at.desc()).limit(100).all()
    return render_template("modules/inventory/damaged.html", warehouses=warehouses, products=products, damaged=damaged)


@inventory_bp.route("/movements/<int:movement_id>/reverse", methods=["POST"])
@permission_required("inventory.reverse")
def reverse_movement(movement_id):
    movement = db.session.get(StockMovement, movement_id)
    if movement is None:
        flash("الحركة غير موجودة", "error")
        return redirect(url_for("inventory.movements"))
    try:
        user = get_current_user()
        InventoryService.reverse_movement(movement, user.id, request.form.get("reason", "عكس حركة معتمدة").strip())
        db.session.commit()
        flash("تم عكس الحركة بحركة مرتدة واضحة", "success")
    except (InventoryError, ValueError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("inventory.movements"))
