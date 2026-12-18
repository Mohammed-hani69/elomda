from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

from app.extensions import db
from app.modules.accounting.services import AccountingError, AccountingService
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.treasury.services import TreasuryError, TreasuryService


class ExpenseError(ValueError):
    pass


class ExpenseService:
    @staticmethod
    def approve_expense(expense, approved_by_id, commit=True):
        if expense.status == "approved":
            return expense

        expense_account = expense.expense_account or (
            expense.category.account if expense.category is not None else None
        )
        if expense_account is None:
            raise ExpenseError("فئة المصروف غير مربوطة بحساب")

        from app.modules.accounting.models import Account
        accrued_account = Account.query.filter_by(code="2102").first()
        if accrued_account is None:
            raise ExpenseError("حساب المصروفات المستحقة غير معرف")

        entry = AccountingService.create_entry(
            reference=f"EXP-{expense.reference}",
            description=expense.description or f"مصروف {expense.reference}",
            source_type="expense",
            source_id=expense.id,
            lines=(
                {"account_id": expense_account.id, "debit": expense.total_amount, "credit": 0, "description": expense.description},
                {"account_id": accrued_account.id, "debit": 0, "credit": expense.total_amount, "description": "مصاريف مستحقة/دفع مباشر"},
            ),
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(entry, approved_by_id, commit=commit)
        expense.status = "approved"
        expense.approved_at = datetime.now(timezone.utc)
        if commit:
            db.session.commit()
        return expense

    @staticmethod
    def approve_payment(payment, approved_by_id):
        if payment.status == "approved":
            return payment

        expense = payment.expense
        if expense.status != "approved":
            raise ExpenseError("يجب اعتماد المصروف قبل الدفع")

        paid = sum((item.amount for item in ExpensePayment.query.filter_by(expense_id=expense.id, status="approved").all()), Decimal("0"))
        if paid + payment.amount > expense.total_amount:
            raise ExpenseError("دفعات المصروف تتجاوز إجمالي المصروف")

        try:
            payment.payment_method = TreasuryService.validate_payment_method(payment.payment_method)
        except TreasuryError as error:
            raise ExpenseError(str(error))
        from app.modules.accounting.models import Account
        accrued_account = Account.query.filter_by(code="2102").first()
        if accrued_account is None:
            raise ExpenseError("حساب المصروفات المستحقة غير معرف")

        from app.modules.treasury.models import TreasuryVoucher
        voucher = TreasuryVoucher(
            reference=f"EXPP-{payment.reference}",
            voucher_type="payment",
            counter_account_id=accrued_account.id,
            cashbox_id=payment.cashbox_id,
            bank_account_id=payment.bank_account_id,
            wallet_account_id=payment.wallet_account_id,
            payment_method=payment.payment_method,
            amount=payment.amount,
            status="draft",
            description=f"سداد مصروف {expense.reference}",
            created_by_id=approved_by_id,
        )
        db.session.add(voucher)
        db.session.flush()
        TreasuryService.approve_voucher(voucher, approved_by_id, commit=False)
        payment.treasury_voucher_id = voucher.id
        payment.status = "approved"
        db.session.commit()
        return payment
