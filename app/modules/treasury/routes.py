from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryTransfer, TreasuryVoucher
from app.modules.treasury.services import TreasuryError, TreasuryService


treasury_bp = Blueprint("treasury", __name__, url_prefix="/treasury")


@treasury_bp.route("/cashboxes", methods=["GET", "POST"])
@permission_required("treasury.view")
def cashboxes():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            cashbox = Cashbox(
                code=request.form.get("code", "").strip(),
                name=request.form.get("name", "").strip(),
                opening_balance=TreasureAmount(request.form.get("opening_balance", "0")),
            )
            if not cashbox.code or not cashbox.name:
                raise TreasuryError("رمز الخزينة واسمها مطلوبان")
            db.session.add(cashbox)
            db.session.commit()
            flash("تم إضافة الخزينة", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    cashboxes = Cashbox.query.order_by(Cashbox.name.asc()).all()
    return render_template("modules/treasury/cashboxes.html", cashboxes=cashboxes)


def TreasureAmount(value):
    from decimal import Decimal, InvalidOperation
    try:
        amount = Decimal(str(value or "0"))
    except (InvalidOperation, ValueError, TypeError):
        raise TreasuryError("الرصيد الافتتاحي غير صحيح")
    if amount < 0:
        raise TreasuryError("الرصيد الافتتاحي لا يمكن أن يكون سالبًا")
    return amount


@treasury_bp.route("/banks", methods=["GET", "POST"])
@permission_required("treasury.view")
def banks():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            bank = BankAccount(
                code=request.form.get("code", "").strip(),
                name=request.form.get("name", "").strip(),
                bank_name=request.form.get("bank_name", "").strip() or None,
                account_number=request.form.get("account_number", "").strip() or None,
                opening_balance=TreasureAmount(request.form.get("opening_balance", "0")),
            )
            if not bank.code or not bank.name:
                raise TreasuryError("رمز حساب البنك واسمه مطلوبان")
            db.session.add(bank)
            db.session.commit()
            flash("تم إضافة حساب البنك", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    banks = BankAccount.query.order_by(BankAccount.name.asc()).all()
    return render_template("modules/treasury/banks.html", banks=banks)


@treasury_bp.route("/vouchers", methods=["GET", "POST"])
@permission_required("treasury.view")
def vouchers():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            voucher = TreasuryVoucher(
                reference=request.form.get("reference", "").strip(),
                voucher_type=request.form.get("voucher_type", "receipt"),
                party_type=request.form.get("party_type") or None,
                party_id=int(request.form.get("party_id") or 0) or None,
                invoice_type=request.form.get("invoice_type") or None,
                invoice_id=int(request.form.get("invoice_id") or 0) or None,
                cashbox_id=int(request.form.get("cashbox_id") or 0) or None,
                bank_account_id=int(request.form.get("bank_account_id") or 0) or None,
                amount=TreasureAmount(request.form.get("amount", "0")),
                description=request.form.get("description", "").strip() or None,
                created_by_id=get_current_user().id,
            )
            if not voucher.reference:
                raise TreasuryError("رقم السند مطلوب")
            db.session.add(voucher)
            db.session.flush()
            TreasuryService.approve_voucher(voucher, get_current_user().id)
            flash("تم اعتماد سند الخزينة", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    vouchers = TreasuryVoucher.query.order_by(TreasuryVoucher.created_at.desc()).limit(300).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).all()
    banks = BankAccount.query.filter_by(is_active=True).all()
    return render_template("modules/treasury/vouchers.html", vouchers=vouchers, cashboxes=cashboxes, banks=banks)


@treasury_bp.route("/transfers", methods=["GET", "POST"])
@permission_required("treasury.view")
def transfers():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            transfer = TreasuryTransfer(
                reference=request.form.get("reference", "").strip(),
                from_type=request.form.get("from_type", "cashbox"),
                from_id=int(request.form.get("from_id") or 0),
                to_type=request.form.get("to_type", "bank"),
                to_id=int(request.form.get("to_id") or 0),
                amount=TreasureAmount(request.form.get("amount", "0")),
                created_by_id=get_current_user().id,
            )
            db.session.add(transfer)
            db.session.flush()
            TreasuryService.approve_transfer(transfer, get_current_user().id)
            flash("تم اعتماد تحويل الخزينة", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    transfers = TreasuryTransfer.query.order_by(TreasuryTransfer.created_at.desc()).limit(300).all()
    cashboxes = Cashbox.query.filter_by(is_active=True).all()
    banks = BankAccount.query.filter_by(is_active=True).all()
    return render_template("modules/treasury/transfers.html", transfers=transfers, cashboxes=cashboxes, banks=banks)
