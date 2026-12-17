from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from app.extensions import db
from app.modules.auth.decorators import login_required, permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Branch, Warehouse
from app.modules.inventory.models import StockBalance
from app.modules.warehouses.services import WarehouseService


warehouses_bp = Blueprint("warehouses", __name__, url_prefix="/warehouses")


@warehouses_bp.route("", methods=["GET", "POST"])
@login_required
def index():
    user = get_current_user()
    if request.method == "POST":
        if not user.has_permission("warehouses.create"):
            abort(403)
        try:
            warehouse = WarehouseService.create_warehouse(
                request.form.get("name", ""),
                int(request.form.get("branch_id") or 0) or None,
                request.form.get("location", ""),
                request.form.get("is_active") == "on",
            )
            flash("تم إضافة المخزن بنجاح", "success")
            if user.has_permission("inventory.view"):
                return redirect(url_for("warehouses.index", warehouse_id=warehouse.id))
            return redirect(url_for("warehouses.index"))
        except (ValueError, TypeError) as error:
            flash(str(error), "error")

    if not (
        user.has_permission("warehouses.view")
        or user.has_permission("inventory.view")
        or user.has_permission("warehouses.create")
    ):
        abort(403)

    warehouse_id = request.args.get("warehouse_id", type=int)
    warehouses = Warehouse.query.order_by(Warehouse.name.asc()).all()
    selected_warehouse = None
    balances = []
    if warehouse_id is not None:
        if not user.has_permission("inventory.view"):
            abort(403)
        selected_warehouse = db.session.get(Warehouse, warehouse_id)
        if selected_warehouse is None:
            abort(404)
        balances = StockBalance.query.filter_by(
            warehouse_id=warehouse_id
        ).order_by(StockBalance.updated_at.desc()).all()

    balance_stats = {}
    if user.has_permission("inventory.view"):
        balance_stats = {
            warehouse_id: {"products": product_count or 0, "quantity": quantity or 0}
            for warehouse_id, product_count, quantity in db.session.query(
                StockBalance.warehouse_id,
                func.count(StockBalance.product_id),
                func.coalesce(func.sum(StockBalance.available_quantity), 0),
            ).group_by(StockBalance.warehouse_id).all()
        }

    branches = []
    if user.has_permission("warehouses.create"):
        branches = Branch.query.filter_by(is_active=True).order_by(Branch.name.asc()).all()

    return render_template(
        "modules/warehouses/index.html",
        warehouses=warehouses,
        selected_warehouse=selected_warehouse,
        balances=balances,
        balance_stats=balance_stats,
        branches=branches,
        show_create_form=request.args.get("create") == "1" or request.method == "POST",
    )


@warehouses_bp.route("/new", methods=["GET", "POST"])
@permission_required("warehouses.create")
def create():
    if request.method == "GET":
        return redirect(url_for("warehouses.index", create=1))
    try:
        warehouse = WarehouseService.create_warehouse(
            request.form.get("name", ""),
            int(request.form.get("branch_id") or 0) or None,
            request.form.get("location", ""),
            request.form.get("is_active") == "on",
        )
        flash("تم إضافة المخزن بنجاح", "success")
        if get_current_user().has_permission("inventory.view"):
            return redirect(url_for("warehouses.index", warehouse_id=warehouse.id))
        return redirect(url_for("warehouses.index"))
    except (ValueError, TypeError) as error:
        flash(str(error), "error")
        return redirect(url_for("warehouses.index", create=1))


@warehouses_bp.route("/<int:warehouse_id>/edit", methods=["GET", "POST"])
@permission_required("warehouses.edit")
def edit(warehouse_id):
    warehouse = db.session.get(Warehouse, warehouse_id)
    if warehouse is None:
        flash("المخزن غير موجود", "error")
        return redirect(url_for("warehouses.index"))

    branches = Branch.query.filter_by(is_active=True).order_by(Branch.name.asc()).all()
    if request.method == "POST":
        try:
            WarehouseService.update_warehouse(
                warehouse,
                request.form.get("name", ""),
                int(request.form.get("branch_id") or 0) or None,
                request.form.get("location", ""),
                request.form.get("is_active") == "on",
            )
            flash("تم حفظ بيانات المخزن", "success")
            return redirect(url_for("warehouses.index"))
        except (ValueError, TypeError) as error:
            flash(str(error), "error")

    return render_template("modules/warehouses/form.html", warehouse=warehouse, branches=branches)
