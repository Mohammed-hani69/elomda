from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.suppliers.models import Supplier, SupplierTransaction
from app.modules.suppliers.services import SupplierService


suppliers_bp = Blueprint("suppliers", __name__, url_prefix="/suppliers")


@suppliers_bp.route("", methods=["GET"])
@permission_required("suppliers.view")
def index():
    search = request.args.get("q", "").strip()
    query = Supplier.query
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Supplier.name.ilike(like), Supplier.code.ilike(like), Supplier.phone.ilike(like), Supplier.tax_number.ilike(like)))
    suppliers = query.order_by(Supplier.name.asc()).all()
    return render_template("modules/suppliers/index.html", suppliers=suppliers, search=search)


@suppliers_bp.route("/new", methods=["GET", "POST"])
@permission_required("suppliers.create")
def create():
    if request.method == "POST":
        try:
            supplier = SupplierService.create_supplier(request.form, get_current_user().id)
            flash("تم إضافة المورد بنجاح", "success")
            return redirect(url_for("suppliers.detail", supplier_id=supplier.id))
        except (ValueError, TypeError) as error:
            flash(str(error), "error")
    return render_template("modules/suppliers/form.html", supplier=None)


@suppliers_bp.route("/<int:supplier_id>")
@permission_required("suppliers.view")
def detail(supplier_id):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        flash("المورد غير موجود", "error")
        return redirect(url_for("suppliers.index"))

    transactions = SupplierTransaction.query.filter_by(supplier_id=supplier.id).order_by(SupplierTransaction.created_at.desc()).all()
    balance = SupplierService.account_balance(supplier)
    return render_template("modules/suppliers/detail.html", supplier=supplier, transactions=transactions, balance=balance)


@suppliers_bp.route("/<int:supplier_id>/edit", methods=["GET", "POST"])
@permission_required("suppliers.edit")
def edit(supplier_id):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        flash("المورد غير موجود", "error")
        return redirect(url_for("suppliers.index"))

    if request.method == "POST":
        try:
            SupplierService.update_supplier(supplier, request.form, get_current_user().id)
            flash("تم حفظ بيانات المورد", "success")
            return redirect(url_for("suppliers.detail", supplier_id=supplier.id))
        except (ValueError, TypeError) as error:
            flash(str(error), "error")

    return render_template("modules/suppliers/form.html", supplier=supplier)


@suppliers_bp.route("/<int:supplier_id>/toggle", methods=["POST"])
@permission_required("suppliers.disable")
def toggle(supplier_id):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        flash("المورد غير موجود", "error")
        return redirect(url_for("suppliers.index"))

    SupplierService.set_active(supplier, not supplier.is_active)
    flash("تم تغيير حالة المورد", "success")
    return redirect(url_for("suppliers.detail", supplier_id=supplier.id))


@suppliers_bp.route("/<int:supplier_id>/statement")
@permission_required("suppliers.statement")
def statement(supplier_id):
    supplier = db.session.get(Supplier, supplier_id)
    if supplier is None:
        flash("المورد غير موجود", "error")
        return redirect(url_for("suppliers.index"))

    transactions = SupplierTransaction.query.filter_by(supplier_id=supplier.id).order_by(SupplierTransaction.created_at.asc()).all()
    running_balance = 0
    statement_rows = []
    from decimal import Decimal
    running_balance = Decimal("0")
    for transaction in transactions:
        running_balance += transaction.credit_amount - transaction.debit_amount
        statement_rows.append({"transaction": transaction, "balance": running_balance})

    return render_template("modules/suppliers/statement.html", supplier=supplier, statement_rows=statement_rows, balance=running_balance)
