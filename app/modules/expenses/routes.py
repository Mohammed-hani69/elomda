from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.expenses.models import Expense, ExpenseCategory, ExpensePayment
from app.modules.expenses.services import ExpenseError, ExpenseService
from app.modules.treasury.models import BankAccount, Cashbox, WalletAccount
from app.modules.treasury.services import TreasuryError, TreasuryService


expenses_bp = Blueprint("expenses", __name__, url_prefix="/expenses")


def decimal(value):
    try:
        return Decimal(str(value or "0"))
    except (InvalidOperation, ValueError, TypeError):
        return None


@expenses_bp.route("/categories", methods=["GET", "POST"])
@permission_required("expenses.view")
def categories():
    if request.method == "POST":
        if "expenses.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        from app.modules.accounting.models import Account
        category = ExpenseCategory(
            code=request.form.get("code", "").strip(),
            name=request.form.get("name", "").strip(),
            account_id=int(request.form.get("account_id") or 0) or None,
        )
        db.session.add(category)
        try:
            db.session.commit()
            flash("تم إضافة تصنيف المصروف", "success")
        except Exception:
            db.session.rollback()
            flash("رمز تصنيف المصروف مستخدم بالفعل", "error")

    categories = ExpenseCategory.query.order_by(ExpenseCategory.name.asc()).all()
    from app.modules.accounting.models import Account
    accounts = Account.query.filter_by(is_active=True).order_by(Account.code.asc()).all()
    return render_template("modules/expenses/categories.html", categories=categories, accounts=accounts)


@expenses_bp.route("", methods=["GET", "POST"])
@permission_required("expenses.view")
def index():
    if request.method == "POST":
        if "expenses.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            amount = decimal(request.form.get("amount", "0"))
            tax = decimal(request.form.get("tax_amount", "0"))
            if amount is None or tax is None or amount < 0 or tax < 0:
                raise ExpenseError("قيم المصروف غير صحيحة")
            expense = Expense(
                reference=request.form.get("reference", "").strip(),
                category_id=int(request.form.get("category_id") or 0),
                amount=amount,
                tax_amount=tax,
                total_amount=amount + tax,
                description=request.form.get("description", "").strip() or None,
                created_by_id=get_current_user().id,
            )
            db.session.add(expense)
            db.session.flush()
            ExpenseService.approve_expense(expense, get_current_user().id)
            flash("تم اعتماد المصروف وإنشاء قيده المحاسبي", "success")
        except (ExpenseError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    expenses = Expense.query.order_by(Expense.created_at.desc()).limit(300).all()
    categories = ExpenseCategory.query.filter_by(is_active=True).order_by(ExpenseCategory.name.asc()).all()
    return render_template("modules/expenses/index.html", expenses=expenses, categories=categories)


@expenses_bp.route("/payments", methods=["GET", "POST"])
@permission_required("expenses.view")
def payments():
    if request.method == "POST":
        if "expenses.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            amount = decimal(request.form.get("amount", "0"))
            if amount is None or amount <= 0:
                raise ExpenseError("قيمة دفعة المصروف غير صحيحة")
            destination_fields = TreasuryService.destination_fields(request.form.get("destination"))
            payment = ExpensePayment(
                reference=request.form.get("reference", "").strip(),
                expense_id=int(request.form.get("expense_id") or 0),
                **destination_fields,
                amount=amount,
                payment_method=TreasuryService.validate_payment_method(request.form.get("payment_method")),
                created_by_id=get_current_user().id,
            )
            db.session.add(payment)
            db.session.flush()
            ExpenseService.approve_payment(payment, get_current_user().id)
            flash("تم اعتماد دفعة المصروف وإنشاء قيدها", "success")
        except (ExpenseError, TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    payments = ExpensePayment.query.order_by(ExpensePayment.payment_date.desc()).limit(300).all()
    expenses = Expense.query.filter_by(status="approved").order_by(Expense.created_at.desc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).all()
    banks = BankAccount.query.filter_by(is_active=True).all()
    wallets = WalletAccount.query.filter_by(is_active=True).all()
    return render_template(
        "modules/expenses/payments.html",
        payments=payments,
        expenses=expenses,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
    )
