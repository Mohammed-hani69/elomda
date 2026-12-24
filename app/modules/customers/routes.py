from datetime import datetime
from decimal import Decimal

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.customers.models import Customer, CustomerCategory, CustomerTransaction
from app.modules.customers.services import CustomerPaymentService, CustomerService
from app.modules.sales.models import CustomerPayment, Quotation, SalesInvoice, SalesOrder
from app.modules.treasury.models import BankAccount, Cashbox, WalletAccount


customers_bp = Blueprint("customers", __name__, url_prefix="/customers")


@customers_bp.route("", methods=["GET"])
@permission_required("customers.view")
def index():
    search = request.args.get("q", "").strip()
    category_id = request.args.get("category_id", type=int)
    customer_type = request.args.get("customer_type", "").strip()

    query = Customer.query.filter(Customer.is_walk_in.is_(False))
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
    payments = CustomerPayment.query.filter_by(customer_id=customer.id).order_by(CustomerPayment.payment_date.desc()).limit(10).all()
    quotations = Quotation.query.filter_by(customer_id=customer.id).order_by(Quotation.created_at.desc()).all()
    registered_customers = Customer.query.filter(
        Customer.is_walk_in.is_(False),
        Customer.is_active.is_(True),
        Customer.id != customer.id,
    ).order_by(Customer.name.asc()).all() if customer.is_walk_in else []
    summary = CustomerService.account_summary(customer)
    return render_template(
        "modules/customers/detail.html",
        customer=customer,
        transactions=transactions,
        payments=payments,
        quotations=quotations,
        registered_customers=registered_customers,
        summary=summary,
    )


@customers_bp.route("/<int:customer_id>/payments/new", methods=["GET", "POST"])
@permission_required("sales.collect")
def create_payment(customer_id):
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        abort(404)

    if request.method == "POST":
        try:
            payment = CustomerPaymentService.register_payment(
                customer=customer,
                amount_value=request.form.get("amount"),
                destination=request.form.get("destination"),
                payment_method=request.form.get("payment_method"),
                notes=request.form.get("notes", ""),
                created_by_id=get_current_user().id,
            )
            flash("تم تسجيل الدفعة واعتماد سند القبض", "success")
            return redirect(url_for(
                "customers.payment_receipt",
                customer_id=customer.id,
                payment_id=payment.id,
            ))
        except (ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    balance = CustomerService.account_summary(customer)["balance"]
    invoices = SalesInvoice.query.filter(
        SalesInvoice.customer_id == customer.id,
        SalesInvoice.status.in_(("approved", "paid")),
        SalesInvoice.total_amount > SalesInvoice.paid_amount,
    ).order_by(SalesInvoice.created_at.asc(), SalesInvoice.id.asc()).all()
    invoice_balance = sum(
        (invoice.total_amount - invoice.paid_amount for invoice in invoices),
        Decimal("0"),
    )
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()
    return render_template(
        "modules/customers/payment_form.html",
        customer=customer,
        balance=balance,
        invoices=invoices,
        invoice_balance=invoice_balance,
        payment_limit=min(balance, invoice_balance),
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        form_amount=request.form.get("amount", ""),
        form_destination=request.form.get("destination", ""),
        form_payment_method=request.form.get("payment_method", "cash"),
        form_notes=request.form.get("notes", ""),
    )


@customers_bp.route("/<int:customer_id>/payments/<int:payment_id>/print")
@permission_required("sales.collect")
def payment_receipt(customer_id, payment_id):
    customer = db.session.get(Customer, customer_id)
    payment = CustomerPayment.query.filter_by(
        id=payment_id,
        customer_id=customer_id,
    ).first()
    if customer is None or payment is None:
        abort(404)
    return render_template(
        "modules/customers/payment_receipt.html",
        customer=customer,
        payment=payment,
    )


@customers_bp.route("/<int:customer_id>/convert-walk-in", methods=["POST"])
@permission_required("customers.edit")
def convert_walk_in(customer_id):
    walk_in = db.session.get(Customer, customer_id)
    if walk_in is None or not walk_in.is_walk_in:
        flash("العميل غير موجود أو ليس عميلًا عاديًا", "error")
        return redirect(url_for("customers.index"))

    target_id = int(request.form.get("registered_customer_id") or 0)
    target = db.session.get(Customer, target_id)
    if target is None or target.is_walk_in or not target.is_active:
        flash("اختر عميلًا مسجلًا صالحًا للتحويل", "error")
        return redirect(url_for("customers.detail", customer_id=walk_in.id))

    SalesInvoice.query.filter_by(customer_id=walk_in.id).update(
        {SalesInvoice.customer_id: target.id, SalesInvoice.walk_in_name: None},
        synchronize_session=False,
    )
    Quotation.query.filter_by(customer_id=walk_in.id).update(
        {Quotation.customer_id: target.id, Quotation.walk_in_name: None},
        synchronize_session=False,
    )
    SalesOrder.query.filter_by(customer_id=walk_in.id).update(
        {SalesOrder.customer_id: target.id},
        synchronize_session=False,
    )
    CustomerPayment.query.filter_by(customer_id=walk_in.id).update(
        {CustomerPayment.customer_id: target.id},
        synchronize_session=False,
    )
    CustomerTransaction.query.filter_by(customer_id=walk_in.id).update(
        {CustomerTransaction.customer_id: target.id},
        synchronize_session=False,
    )

    db.session.flush()
    db.session.delete(walk_in)
    db.session.commit()
    flash("تم تحويل العميل العادي وربط مستنداته بالعميل المسجل", "success")
    return redirect(url_for("customers.detail", customer_id=target.id))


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
