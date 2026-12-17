from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

from app.extensions import db
from app.modules.accounting.services import AccountingError, AccountingService
from app.modules.expenses.models import Expense, ExpensePayment


class ExpenseError(ValueError):
    pass


class ExpenseService:
    @staticmethod
    def approve_expense(expense, approved_by_id):
        if expense.status == "approved":
            return expense

        category = expense.category
        if category.account_id is None:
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
                {"account_id": category.account_id, "debit": expense.total_amount, "credit": 0, "description": expense.description},
                {"account_id": accrued_account.id, "debit": 0, "credit": expense.total_amount, "description": "مصاريف مستحقة/دفع مباشر"},
            ),
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(entry, approved_by_id)
        expense.status = "approved"
        expense.approved_at = datetime.now(timezone.utc)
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

        from app.modules.accounting.models import Account
        accrued_account = Account.query.filter_by(code="2102").first()
        if accrued_account is None:
            raise ExpenseError("حساب المصروفات المستحقة غير معرف")

        if payment.cashbox_id:
            from app.modules.treasury.models import Cashbox
            cashbox = db.session.get(Cashbox, payment.cashbox_id)
            account = Account.query.filter_by(code=f"CASH-{cashbox.code}").first() if cashbox else None
        else:
            from app.modules.treasury.models import BankAccount
            bank = db.session.get(BankAccount, payment.bank_account_id)
            account = Account.query.filter_by(code=f"BANK-{bank.code}").first() if bank else None

        if account is None:
            raise ExpenseError("حساب الخزينة أو البنك غير موجود")

        entry = AccountingService.create_entry(
            reference=f"EXPP-{payment.reference}",
            description=f"سداد مصروف {expense.reference}",
            source_type="expense_payment",
            source_id=payment.id,
            lines=(
                {"account_id": accrued_account.id, "debit": payment.amount, "credit": 0, "description": "سداد مصروف"},
                {"account_id": account.id, "debit": 0, "credit": payment.amount, "description": payment.reference},
            ),
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(entry, approved_by_id)
        payment.status = "approved"
        db.session.commit()
        return payment
