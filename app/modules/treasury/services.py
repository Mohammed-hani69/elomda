from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.modules.accounting.services import AccountingError, AccountingService
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryTransfer, TreasuryVoucher


class TreasuryError(ValueError):
    pass


class TreasuryService:
    @staticmethod
    def decimal_amount(value):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise TreasuryError("قيمة المبلغ غير صحيحة")
        if amount <= 0:
            raise TreasuryError("قيمة المبلغ يجب أن تكون أكبر من صفر")
        return amount

    @staticmethod
    def approve_voucher(voucher, approved_by_id, commit=True):
        if voucher.status == "approved":
            return voucher
        if voucher.status == "cancelled":
            raise TreasuryError("لا يمكن اعتماد سند ملغي")

        amount = TreasuryService.decimal_amount(voucher.amount)
        account_id = TreasuryService._treasury_account_id(voucher.cashbox_id, voucher.bank_account_id)

        party_account_id = TreasuryService._party_account_id(voucher.party_type)
        if party_account_id is None:
            raise TreasuryError("حساب الطرف غير معروف")

        if voucher.voucher_type == "receipt":
            TreasuryService._validate_receipt_balance(voucher, amount)
            lines = (
                {"account_id": account_id, "debit": amount, "credit": 0, "description": voucher.description},
                {"account_id": party_account_id, "debit": 0, "credit": amount, "description": "سند قبض"},
            )
        else:
            TreasuryService._validate_payment_balance(voucher, amount)
            lines = (
                {"account_id": party_account_id, "debit": amount, "credit": 0, "description": "سند صرف"},
                {"account_id": account_id, "debit": 0, "credit": amount, "description": voucher.description},
            )

        entry = AccountingService.create_entry(
            reference=f"TRES-{voucher.reference}",
            description=voucher.description or ("سند قبض" if voucher.voucher_type == "receipt" else "سند صرف"),
            source_type="treasury_voucher",
            source_id=voucher.id,
            lines=lines,
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(entry, approved_by_id, commit=commit)
        voucher.status = "approved"
        voucher.approved_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        if commit:
            db.session.commit()
        return voucher

    @staticmethod
    def approve_transfer(transfer, approved_by_id):
        if transfer.status == "approved":
            return transfer

        amount = TreasuryService.decimal_amount(transfer.amount)
        source_account_id = TreasuryService._destination_account_id(transfer.from_type, transfer.from_id)
        target_account_id = TreasuryService._destination_account_id(transfer.to_type, transfer.to_id)
        if source_account_id is None or target_account_id is None:
            raise TreasuryError("حساب التحويل غير موجود")

        entry = AccountingService.create_entry(
            reference=f"XFER-{transfer.reference}",
            description="تحويل خزينة أو بنك",
            source_type="treasury_transfer",
            source_id=transfer.id,
            lines=(
                {"account_id": target_account_id, "debit": amount, "credit": 0},
                {"account_id": source_account_id, "debit": 0, "credit": amount},
            ),
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(entry, approved_by_id)
        transfer.status = "approved"
        db.session.commit()
        return transfer

    @staticmethod
    def _treasury_account_id(cashbox_id, bank_account_id):
        if cashbox_id:
            cashbox = db.session.get(Cashbox, cashbox_id)
            if cashbox:
                account = __import__("app.modules.accounting.models", fromlist=["Account"]).Account.query.filter_by(code=f"CASH-{cashbox.code}").first()
                if account:
                    return account.id
        if bank_account_id:
            bank = db.session.get(BankAccount, bank_account_id)
            if bank:
                account = __import__("app.modules.accounting.models", fromlist=["Account"]).Account.query.filter_by(code=f"BANK-{bank.code}").first()
                if account:
                    return account.id
        return None

    @staticmethod
    def _party_account_id(party_type):
        from app.modules.accounting.models import Account
        if party_type == "customer":
            return Account.query.filter_by(code="1201").first().id if Account.query.filter_by(code="1201").first() else None
        if party_type == "supplier":
            return Account.query.filter_by(code="2101").first().id if Account.query.filter_by(code="2101").first() else None
        return None

    @staticmethod
    def _destination_account_id(destination_type, destination_id):
        if destination_type == "cashbox":
            cashbox = db.session.get(Cashbox, destination_id)
            if cashbox:
                from app.modules.accounting.models import Account
                account = Account.query.filter_by(code=f"CASH-{cashbox.code}").first()
                if account:
                    return account.id
        if destination_type == "bank":
            bank = db.session.get(BankAccount, destination_id)
            if bank:
                from app.modules.accounting.models import Account
                account = Account.query.filter_by(code=f"BANK-{bank.code}").first()
                if account:
                    return account.id
        return None

    @staticmethod
    def _validate_receipt_balance(voucher, amount):
        if voucher.invoice_type == "sales_invoice" and voucher.invoice_id:
            from app.modules.sales.models import SalesInvoice
            invoice = db.session.get(SalesInvoice, voucher.invoice_id)
            if invoice:
                if amount > invoice.total_amount - invoice.paid_amount:
                    raise TreasuryError("التحصيل يتجاوز الرصيد المستحق للفاتورة")

    @staticmethod
    def _validate_payment_balance(voucher, amount):
        if voucher.invoice_type == "purchase_invoice" and voucher.invoice_id:
            from app.modules.purchases.models import PurchaseInvoice
            invoice = db.session.get(PurchaseInvoice, voucher.invoice_id)
            if invoice:
                if amount > invoice.total_amount - invoice.paid_amount:
                    raise TreasuryError("الدفعة تتجاوز رصيد فاتورة المشتريات")
