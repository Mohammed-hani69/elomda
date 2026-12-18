from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from app.extensions import db
from app.modules.accounting.services import AccountingError, AccountingService
from app.modules.treasury.models import BankAccount, Cashbox, TreasuryTransfer, TreasuryVoucher, WalletAccount


class TreasuryError(ValueError):
    pass


class TreasuryService:
    PAYMENT_METHODS = {
        "cash": "نقدي",
        "bank_transfer": "تحويل بنكي",
        "instapay": "إنستاباي",
        "wallet": "محفظة إلكترونية",
        "check": "شيك",
        "other": "أخرى",
    }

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
        account_id = TreasuryService._treasury_account_id(
            voucher.cashbox_id,
            voucher.bank_account_id,
            voucher.wallet_account_id,
        )
        if account_id is None:
            raise TreasuryError("حساب الخزينة أو البنك أو المحفظة غير مربوط بحساب محاسبي نشط")

        party_account_id = voucher.counter_account_id or TreasuryService._party_account_id(voucher.party_type)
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
        if transfer.from_type == transfer.to_type and transfer.from_id == transfer.to_id:
            raise TreasuryError("لا يمكن التحويل إلى نفس الحساب")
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
    def _treasury_account_id(cashbox_id, bank_account_id, wallet_account_id=None):
        if cashbox_id:
            cashbox = db.session.get(Cashbox, cashbox_id)
            if cashbox:
                if cashbox.account_id and cashbox.account.is_active:
                    return cashbox.account_id
                return TreasuryService._account_for_destination(
                    f"CASH-{cashbox.code}",
                    f"خزينة - {cashbox.name}",
                    cashbox.account_id,
                )
        if bank_account_id:
            bank = db.session.get(BankAccount, bank_account_id)
            if bank:
                if bank.account_id and bank.account.is_active:
                    return bank.account_id
                return TreasuryService._account_for_destination(
                    f"BANK-{bank.code}",
                    f"بنك - {bank.name}",
                    bank.account_id,
                )
        if wallet_account_id:
            wallet = db.session.get(WalletAccount, wallet_account_id)
            if wallet:
                from app.modules.accounting.models import Account
                if wallet.account_id and wallet.account.is_active:
                    return wallet.account_id
                account = Account.query.filter_by(code=f"WALLET-{wallet.code}").first()
                if account and account.is_active:
                    return account.id
        return None

    @staticmethod
    def resolve_destination(destination):
        try:
            destination_type, destination_id_text = destination.split(":", 1)
            destination_id = int(destination_id_text)
        except (AttributeError, ValueError):
            raise TreasuryError("اختر خزينة أو حسابًا بنكيًا أو محفظة صالحة")

        models = {
            "cashbox": Cashbox,
            "bank": BankAccount,
            "wallet": WalletAccount,
        }
        model = models.get(destination_type)
        record = db.session.get(model, destination_id) if model else None
        if record is None or not record.is_active:
            raise TreasuryError("الحساب المالي المختار غير موجود أو غير نشط")
        account_id = TreasuryService._destination_account_id(destination_type, destination_id)
        if account_id is None:
            raise TreasuryError("اربط الحساب المالي بحساب نشط في دليل الحسابات قبل استخدامه")
        return destination_type, record, account_id

    @staticmethod
    def destination_fields(destination):
        destination_type, record, _ = TreasuryService.resolve_destination(destination)
        return {
            "cashbox_id": record.id if destination_type == "cashbox" else None,
            "bank_account_id": record.id if destination_type == "bank" else None,
            "wallet_account_id": record.id if destination_type == "wallet" else None,
        }

    @staticmethod
    def destination_balances(destination_type, accounts):
        destination_fields = {
            "cashbox": "cashbox_id",
            "bank": "bank_account_id",
            "wallet": "wallet_account_id",
        }
        voucher_field = destination_fields.get(destination_type)
        if voucher_field is None:
            raise TreasuryError("نوع الحساب المالي غير صحيح")

        balances = {
            account.id: Decimal(str(account.opening_balance or 0))
            for account in accounts
        }
        if not balances:
            return balances

        voucher_destination = getattr(TreasuryVoucher, voucher_field)
        voucher_totals = (
            db.session.query(
                voucher_destination,
                TreasuryVoucher.voucher_type,
                func.sum(TreasuryVoucher.amount),
            )
            .filter(
                voucher_destination.in_(balances),
                TreasuryVoucher.status == "approved",
            )
            .group_by(voucher_destination, TreasuryVoucher.voucher_type)
            .all()
        )
        for account_id, voucher_type, amount in voucher_totals:
            amount = Decimal(str(amount or 0))
            if voucher_type == "receipt":
                balances[account_id] += amount
            elif voucher_type == "payment":
                balances[account_id] -= amount

        incoming_transfers = (
            db.session.query(TreasuryTransfer.to_id, func.sum(TreasuryTransfer.amount))
            .filter(
                TreasuryTransfer.to_type == destination_type,
                TreasuryTransfer.to_id.in_(balances),
                TreasuryTransfer.status == "approved",
            )
            .group_by(TreasuryTransfer.to_id)
            .all()
        )
        for account_id, amount in incoming_transfers:
            balances[account_id] += Decimal(str(amount or 0))

        outgoing_transfers = (
            db.session.query(TreasuryTransfer.from_id, func.sum(TreasuryTransfer.amount))
            .filter(
                TreasuryTransfer.from_type == destination_type,
                TreasuryTransfer.from_id.in_(balances),
                TreasuryTransfer.status == "approved",
            )
            .group_by(TreasuryTransfer.from_id)
            .all()
        )
        for account_id, amount in outgoing_transfers:
            balances[account_id] -= Decimal(str(amount or 0))

        return balances

    @staticmethod
    def validate_payment_method(value):
        if value not in TreasuryService.PAYMENT_METHODS:
            raise TreasuryError("اختر طريقة دفع صحيحة")
        return value

    @staticmethod
    def _account_for_destination(code, name, account_id=None):
        from app.modules.accounting.models import Account

        if account_id:
            account = db.session.get(Account, account_id)
            if (
                account is None
                or not account.is_active
                or account.account_type != "asset"
                or account.normal_balance != "debit"
            ):
                return None
            return account.id

        account = Account.query.filter_by(code=code).first()
        if account:
            return account.id if account.is_active else None
        account = Account(
            code=code,
            name=name,
            account_type="asset",
            normal_balance="debit",
            is_active=True,
        )
        db.session.add(account)
        db.session.flush()
        return account.id

    @staticmethod
    def _party_account_id(party_type):
        from app.modules.accounting.models import Account

        if party_type == "customer":
            code = "1201"
            name = "العملاء - الذمم المدينة"
            account_type = "asset"
            normal_balance = "debit"
        elif party_type == "supplier":
            code = "2101"
            name = "الموردون - الذمم الدائنة"
            account_type = "liability"
            normal_balance = "credit"
        else:
            return None

        account = Account.query.filter_by(code=code).first()
        if account is None:
            account = Account(
                code=code,
                name=name,
                account_type=account_type,
                normal_balance=normal_balance,
                is_active=True,
            )
            db.session.add(account)
            db.session.flush()
        elif (
            not account.is_active
            or account.account_type != account_type
            or account.normal_balance != normal_balance
        ):
            raise TreasuryError(
                f"الحساب {code} موجود لكنه غير نشط أو نوعه/رصيده الطبيعي غير صحيح في دليل الحسابات"
            )
        return account.id

    @staticmethod
    def _destination_account_id(destination_type, destination_id):
        if destination_type == "cashbox":
            cashbox = db.session.get(Cashbox, destination_id)
            if cashbox:
                from app.modules.accounting.models import Account
                if cashbox.account_id and cashbox.account.is_active:
                    return cashbox.account_id
                return TreasuryService._account_for_destination(
                    f"CASH-{cashbox.code}",
                    f"خزينة - {cashbox.name}",
                    cashbox.account_id,
                )
        if destination_type == "bank":
            bank = db.session.get(BankAccount, destination_id)
            if bank:
                from app.modules.accounting.models import Account
                if bank.account_id and bank.account.is_active:
                    return bank.account_id
                return TreasuryService._account_for_destination(
                    f"BANK-{bank.code}",
                    f"بنك - {bank.name}",
                    bank.account_id,
                )
        if destination_type == "wallet":
            wallet = db.session.get(WalletAccount, destination_id)
            if wallet:
                from app.modules.accounting.models import Account
                if wallet.account_id and wallet.account.is_active:
                    return wallet.account_id
                return TreasuryService._account_for_destination(
                    f"WALLET-{wallet.code}",
                    f"محفظة - {wallet.name}",
                    wallet.account_id,
                )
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
