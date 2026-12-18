from datetime import datetime
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.customers.models import Customer, CustomerCategory, CustomerTransaction
from app.modules.customers.services import CustomerService


customers_bp = Blueprint("customers", __name__, url_prefix="/customers")


@customers_bp.route("", methods=["GET"])
@permission_required("customers.view")
def index():
    search = request.args.get("q", "").strip()
    category_id = request.args.get("category_id", type=int)
    customer_type = request.args.get("customer_type", "").strip()

    query = Customer.query
    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(
            Customer.name.ilike(like),
            Customer.code.ilike(like),
            Customer.company_name.ilike(like),
            Customer.phone.ilike(like),
            Customer.tax_number.ilike(like),
        ))
    if category_id:
        query = query.filter(Customer.category_id == category_id)
    if customer_type:
        query = query.filter(Customer.customer_type == customer_type)

    customers = query.order_by(Customer.name.asc()).all()
    categories = CustomerCategory.query.filter_by(is_active=True).order_by(CustomerCategory.name.asc()).all()
    return render_template(
        "modules/customers/index.html",
        customers=customers,
        categories=categories,
        search=search,
        selected_category_id=category_id,
        selected_customer_type=customer_type,
    )


@customers_bp.route("/new", methods=["GET", "POST"])
@permission_required("customers.create")
def create():
    categories = CustomerCategory.query.filter_by(is_active=True).order_by(CustomerCategory.name.asc()).all()

    if request.method == "POST":
        try:
            customer = CustomerService.create_customer(request.form, get_current_user().id)
            flash("تم إضافة العميل بنجاح", "success")
            return redirect(url_for("customers.detail", customer_id=customer.id))
        except (ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template("modules/customers/form.html", customer=None, categories=categories)


@customers_bp.route("/<int:customer_id>")
@permission_required("customers.view")
def detail(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        flash("العميل غير موجود", "error")
        return redirect(url_for("customers.index"))

    transactions = CustomerTransaction.query.filter_by(customer_id=customer.id).order_by(CustomerTransaction.created_at.desc()).limit(200).all()
    summary = CustomerService.account_summary(customer)
    return render_template("modules/customers/detail.html", customer=customer, transactions=transactions, summary=summary)


@customers_bp.route("/<int:customer_id>/edit", methods=["GET", "POST"])
@permission_required("customers.edit")
def edit(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        flash("العميل غير موجود", "error")
        return redirect(url_for("customers.index"))

    categories = CustomerCategory.query.filter_by(is_active=True).order_by(CustomerCategory.name.asc()).all()
    if request.method == "POST":
        try:
            CustomerService.update_customer(customer, request.form, get_current_user().id)
            flash("تم حفظ بيانات العميل", "success")
            return redirect(url_for("customers.detail", customer_id=customer.id))
        except (ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template("modules/customers/form.html", customer=customer, categories=categories)


@customers_bp.route("/<int:customer_id>/toggle", methods=["POST"])
@permission_required("customers.disable")
def toggle(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        flash("العميل غير موجود", "error")
        return redirect(url_for("customers.index"))

    CustomerService.set_active(customer, not customer.is_active)
    flash("تم تغيير حالة العميل", "success")
    return redirect(url_for("customers.detail", customer_id=customer.id))


@customers_bp.route("/<int:customer_id>/statement")
@permission_required("customers.statement")
def statement(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        flash("العميل غير موجود", "error")
        return redirect(url_for("customers.index"))

    transactions = CustomerTransaction.query.filter_by(customer_id=customer.id).order_by(CustomerTransaction.created_at.asc()).all()
    running_balance = Decimal("0")
    statement_rows = []
    for transaction in transactions:
        running_balance += transaction.debit_amount - transaction.credit_amount
        statement_rows.append({"transaction": transaction, "balance": running_balance})

    return render_template(
        "modules/customers/print_statement.html",
        customer=customer,
        statement_rows=statement_rows,
        balance=running_balance,
        debit_total=sum((row["transaction"].debit_amount for row in statement_rows), Decimal("0")),
        credit_total=sum((row["transaction"].credit_amount for row in statement_rows), Decimal("0")),
        statement_date=datetime.now(),
    )
