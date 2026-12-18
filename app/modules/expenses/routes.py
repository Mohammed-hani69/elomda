from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, redirect, render_template, request, url_for
from datetime import datetime
from uuid import uuid4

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


def next_expense_reference():
    latest = Expense.query.order_by(Expense.id.desc()).first()
    next_id = latest.id + 1 if latest else 1
    return f"EXP-{datetime.now().strftime('%Y%m%d')}-{next_id:06d}"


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
    from app.modules.accounting.models import Account

    if request.method == "POST":
        if "expenses.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            amount = decimal(request.form.get("amount", "0"))
            expense_type = " ".join(request.form.get("expense_type", "").split())
            expense_account = db.session.get(
                Account,
                int(request.form.get("expense_account_id") or 0),
            )
            if amount is None or amount <= 0:
                raise ExpenseError("قيم المصروف غير صحيحة")
            if not expense_type:
                raise ExpenseError("نوع المصروف مطلوب")
            if (
                expense_account is None
                or not expense_account.is_active
                or expense_account.account_type != "expense"
            ):
                raise ExpenseError("اختر حساب مصروف نشطًا من دليل الحسابات")
            destination_fields = TreasuryService.destination_fields(
                request.form.get("destination")
            )
            payment_method = TreasuryService.validate_payment_method(
                request.form.get("payment_method")
            )
            expense = Expense(
                reference=f"TMP-{uuid4().hex}",
                category_id=None,
                expense_account_id=expense_account.id,
                amount=amount,
                tax_amount=0,
                total_amount=amount,
                description=expense_type,
                created_by_id=get_current_user().id,
            )
            db.session.add(expense)
            db.session.flush()
            expense.reference = f"EXP-{datetime.now().strftime('%Y%m%d')}-{expense.id:06d}"
            ExpenseService.approve_expense(
                expense,
                get_current_user().id,
                commit=False,
            )
            payment = ExpensePayment(
                reference=f"PAY-{expense.reference}",
                expense_id=expense.id,
                **destination_fields,
                amount=expense.total_amount,
                payment_method=payment_method,
                created_by_id=get_current_user().id,
            )
            db.session.add(payment)
            db.session.flush()
            ExpenseService.approve_payment(payment, get_current_user().id)
            flash("تم اعتماد المصروف وإنشاء قيده المحاسبي", "success")
        except (ExpenseError, TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    expenses = Expense.query.order_by(Expense.created_at.desc()).limit(300).all()
    expense_accounts = Account.query.filter_by(
        account_type="expense",
        is_active=True,
    ).order_by(Account.code.asc()).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).order_by(Cashbox.name.asc()).all()
    banks = BankAccount.query.filter_by(is_active=True).order_by(BankAccount.name.asc()).all()
    wallets = WalletAccount.query.filter_by(is_active=True).order_by(WalletAccount.name.asc()).all()
    return render_template(
        "modules/expenses/index.html",
        expenses=expenses,
        expense_accounts=expense_accounts,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        expense_reference=next_expense_reference(),
    )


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
