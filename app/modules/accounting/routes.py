from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.accounting.services import AccountingError, AccountingService
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user


accounting_bp = Blueprint("accounting", __name__, url_prefix="/accounting")


@accounting_bp.route("/accounts", methods=["GET"])
@permission_required("accounting.view")
def accounts():
    AccountingService.ensure_default_accounts()
    accounts = Account.query.order_by(Account.code.asc()).all()
    return render_template("modules/accounting/accounts.html", accounts=accounts)


@accounting_bp.route("/accounts/new", methods=["POST"])
@permission_required("accounting.manage")
def create_account():
    code = request.form.get("code", "").strip()
    name = request.form.get("name", "").strip()
    account_type = request.form.get("account_type", "asset")
    normal_balance = request.form.get("normal_balance", "debit")
    parent_id = int(request.form.get("parent_id") or 0) or None

    if not code or not name:
        flash("رمز الحساب واسم الحساب مطلوبان", "error")
        return redirect(url_for("accounting.accounts"))

    account = Account(code=code, name=name, account_type=account_type, normal_balance=normal_balance, parent_id=parent_id)
    db.session.add(account)
    try:
        db.session.commit()
        flash("تم إضافة الحساب", "success")
    except Exception:
        db.session.rollback()
        flash("رمز الحساب مستخدم بالفعل", "error")
    return redirect(url_for("accounting.accounts"))


@accounting_bp.route("/journal", methods=["GET"])
@permission_required("accounting.view")
def journal():
    entries = JournalEntry.query.order_by(JournalEntry.entry_date.desc()).limit(500).all()
    accounts = Account.query.filter_by(is_active=True).order_by(Account.code.asc()).all()
    return render_template("modules/accounting/journal.html", entries=entries, accounts=accounts)


@accounting_bp.route("/journal/new", methods=["POST"])
@permission_required("accounting.manage")
def create_journal():
    reference = request.form.get("reference", "").strip()
    description = request.form.get("description", "").strip()
    account_ids = request.form.getlist("account_ids")
    debits = request.form.getlist("debits")
    credits = request.form.getlist("credits")

    lines = []
    for index, account_id in enumerate(account_ids):
        if not account_id:
            continue
        lines.append({
            "account_id": int(account_id),
            "debit": debits[index] if index < len(debits) else "0",
            "credit": credits[index] if index < len(credits) else "0",
        })

    try:
        entry = AccountingService.create_entry(
            reference=reference,
            description=description,
            source_type="manual_journal",
            source_id=abs(hash(reference)) % 2147483647,
            lines=lines,
            created_by_id=get_current_user().id,
        )
        db.session.commit()
        flash("تم حفظ القيد اليومي المسودة", "success")
    except (AccountingError, ValueError, TypeError) as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("accounting.journal"))


@accounting_bp.route("/journal/<int:entry_id>/approve", methods=["POST"])
@permission_required("accounting.approve")
def approve_journal(entry_id):
    entry = db.session.get(JournalEntry, entry_id)
    if entry is None:
        flash("القيد غير موجود", "error")
        return redirect(url_for("accounting.journal"))
    try:
        AccountingService.approve_entry(entry, get_current_user().id)
        flash("تم اعتماد القيد", "success")
    except AccountingError as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("accounting.journal"))


@accounting_bp.route("/journal/<int:entry_id>/reverse", methods=["POST"])
@permission_required("accounting.approve")
def reverse_journal(entry_id):
    entry = db.session.get(JournalEntry, entry_id)
    if entry is None:
        flash("القيد غير موجود", "error")
        return redirect(url_for("accounting.journal"))
    try:
        AccountingService.reverse_entry(entry, get_current_user().id, request.form.get("reason", "تصحيح قيد"))
        flash("تم إنشاء قيد عكسي", "success")
    except AccountingError as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("accounting.journal"))


@accounting_bp.route("/ledger")
@permission_required("accounting.view")
def ledger():
    account_id = request.args.get("account_id", type=int)
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    parsed_from = datetime.strptime(date_from, "%Y-%m-%d").date() if date_from else None
    parsed_to = datetime.strptime(date_to, "%Y-%m-%d").date() if date_to else None
    rows = AccountingService.general_ledger(account_id, parsed_from, parsed_to)
    accounts = Account.query.filter_by(is_active=True).order_by(Account.code.asc()).all()
    return render_template("modules/accounting/ledger.html", rows=rows, accounts=accounts, selected_account_id=account_id)


@accounting_bp.route("/guide")
@permission_required("accounting.view")
def guide():
    return render_template("modules/accounting/guide.html")


@accounting_bp.route("/trial-balance")
@permission_required("accounting.view")
def trial_balance():
    date_to = request.args.get("date_to")
    parsed_to = datetime.strptime(date_to, "%Y-%m-%d").date() if date_to else None
    rows = AccountingService.trial_balance(parsed_to)
    return render_template("modules/accounting/trial_balance.html", rows=rows)
