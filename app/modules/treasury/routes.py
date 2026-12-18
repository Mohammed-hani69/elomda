from datetime import date
from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Branch
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryTransfer, TreasuryVoucher, WalletAccount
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
                code=f"CASH-{uuid4().hex[:12].upper()}",
                name=request.form.get("name", "").strip(),
                opening_balance=TreasureAmount(request.form.get("opening_balance", "0")),
                opening_balance_date=TreasureDate(request.form.get("opening_balance_date")),
                branch_id=active_record_id(Branch, request.form.get("branch_id"), "الفرع"),
                is_active=request.form.get("is_active") == "on",
            )
            if not cashbox.name:
                raise TreasuryError("اسم الخزينة مطلوب")
            db.session.add(cashbox)
            db.session.flush()
            if cashbox.account_id is None:
                cashbox.account_id = TreasuryService._destination_account_id("cashbox", cashbox.id)
            db.session.commit()
            flash("تم إضافة الخزينة", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    cashboxes = Cashbox.query.order_by(Cashbox.name.asc()).all()
    branches = Branch.query.filter_by(is_active=True).order_by(Branch.name.asc()).all()
    return render_template(
        "modules/treasury/cashboxes.html",
        cashboxes=cashboxes,
        branches=branches,
        today=date.today().isoformat(),
    )


def TreasureAmount(value):
    from decimal import Decimal, InvalidOperation
    try:
        amount = Decimal(str(value or "0"))
    except (InvalidOperation, ValueError, TypeError):
        raise TreasuryError("الرصيد الافتتاحي غير صحيح")
    if amount < 0:
        raise TreasuryError("الرصيد الافتتاحي لا يمكن أن يكون سالبًا")
    return amount


def TreasureDate(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        raise TreasuryError("تاريخ الرصيد الافتتاحي غير صحيح")


def active_record_id(model, value, label):
    record_id = int(value or 0)
    if not record_id:
        return None
    record = db.session.get(model, record_id)
    if record is None or not record.is_active:
        raise TreasuryError(f"{label} المحدد غير موجود أو غير نشط")
    return record.id


@treasury_bp.route("/banks", methods=["GET", "POST"])
@permission_required("treasury.view")
def banks():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            bank = BankAccount(
                code=f"BNK-{uuid4().hex[:12].upper()}",
                name=request.form.get("name", "").strip(),
                bank_name=request.form.get("bank_name", "").strip() or None,
                opening_balance=TreasureAmount(request.form.get("opening_balance", "0")),
                opening_balance_date=TreasureDate(request.form.get("opening_balance_date")),
                is_active=request.form.get("is_active") == "on",
            )
            if not bank.name:
                raise TreasuryError("اسم الحساب البنكي مطلوب")
            db.session.add(bank)
            db.session.flush()
            if bank.account_id is None:
                bank.account_id = TreasuryService._destination_account_id("bank", bank.id)
            db.session.commit()
            flash("تم إضافة حساب البنك", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    banks = BankAccount.query.order_by(BankAccount.name.asc()).all()
    return render_template(
        "modules/treasury/banks.html",
        banks=banks,
        today=date.today().isoformat(),
    )


@treasury_bp.route("/wallets", methods=["GET", "POST"])
@permission_required("treasury.view")
def wallets():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            wallet = WalletAccount(
                code=request.form.get("code", "").strip(),
                name=request.form.get("name", "").strip(),
                provider=request.form.get("provider", "").strip() or None,
                wallet_number=request.form.get("wallet_number", "").strip() or None,
                account_holder=request.form.get("account_holder", "").strip() or None,
                opening_balance=TreasureAmount(request.form.get("opening_balance", "0")),
                opening_balance_date=TreasureDate(request.form.get("opening_balance_date")),
                branch_id=active_record_id(Branch, request.form.get("branch_id"), "الفرع"),
                is_active=request.form.get("is_active") == "on",
            )
            if not wallet.code or not wallet.name:
                raise TreasuryError("رمز المحفظة واسمها مطلوبان")
            db.session.add(wallet)
            db.session.flush()
            wallet.account_id = TreasuryService._destination_account_id("wallet", wallet.id)
            if wallet.account_id is None:
                raise TreasuryError("تعذر إنشاء الحساب المحاسبي للمحفظة")
            db.session.commit()
            flash("تم إضافة المحفظة وربطها تلقائيًا بدليل الحسابات", "success")
        except (TreasuryError, ValueError, TypeError) as error:
            db.session.rollback()
            flash(str(error), "error")

    wallets = WalletAccount.query.order_by(WalletAccount.name.asc()).all()
    branches = Branch.query.filter_by(is_active=True).order_by(Branch.name.asc()).all()
    return render_template(
        "modules/treasury/wallets.html",
        wallets=wallets,
        branches=branches,
        today=date.today().isoformat(),
    )


@treasury_bp.route("/vouchers", methods=["GET"])
@permission_required("treasury.view")
def vouchers():
    vouchers = TreasuryVoucher.query.order_by(TreasuryVoucher.created_at.desc()).limit(300).all()
    return render_template("modules/treasury/vouchers.html", vouchers=vouchers)


@treasury_bp.route("/transfers", methods=["GET", "POST"])
@permission_required("treasury.view")
def transfers():
    if request.method == "POST":
        if "treasury.manage" not in get_current_user().permissions:
            from flask import abort
            abort(403)
        try:
            transfer = TreasuryTransfer(
                reference=f"TRF-{uuid4().hex[:12].upper()}",
                from_type=destination_parts(request.form.get("from_destination"))[0],
                from_id=destination_parts(request.form.get("from_destination"))[1],
                to_type=destination_parts(request.form.get("to_destination"))[0],
                to_id=destination_parts(request.form.get("to_destination"))[1],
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
    wallets = WalletAccount.query.filter_by(is_active=True).all()
    destinations = {
        f"{destination_type}:{record.id}": record.name
        for destination_type, records in (
            ("cashbox", Cashbox.query.all()),
            ("bank", BankAccount.query.all()),
            ("wallet", WalletAccount.query.all()),
        )
        for record in records
    }
    return render_template(
        "modules/treasury/transfers.html",
        transfers=transfers,
        cashboxes=cashboxes,
        banks=banks,
        wallets=wallets,
        destinations=destinations,
    )


def destination_parts(value):
    try:
        destination_type, destination_id = value.split(":", 1)
        if destination_type not in {"cashbox", "bank", "wallet"}:
            raise ValueError
        record_id = int(destination_id)
        if record_id <= 0:
            raise ValueError
    except (AttributeError, ValueError):
        raise TreasuryError("حدد حسابًا صالحًا لمصدر التحويل ووجهته")
    TreasuryService.resolve_destination(value)
    return destination_type, record_id
