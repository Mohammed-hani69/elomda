from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

from sqlalchemy import select

from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry, JournalEntryLine


class AccountingError(ValueError):
    pass


class AccountingService:
    DEFAULT_ACCOUNTS = (
        ("1000", "الأصول", "asset", "debit", None),
        ("1010", "الخزائن والنقدية", "asset", "debit", "1000"),
        ("1101", "البنوك والحسابات البنكية", "asset", "debit", "1000"),
        ("1201", "العملاء - الذمم المدينة", "asset", "debit", "1000"),
        ("1301", "المخزون", "asset", "debit", "1000"),
        ("2000", "الخصوم", "liability", "credit", None),
        ("2101", "الموردون - الذمم الدائنة", "liability", "credit", "2000"),
        ("2102", "المصروفات المستحقة", "liability", "credit", "2000"),
        ("3000", "حقوق الملكية", "equity", "credit", None),
        ("3001", "رأس المال", "equity", "credit", "3000"),
        ("4000", "الإيرادات", "income", "credit", None),
        ("4001", "إيرادات المبيعات", "income", "credit", "4000"),
        ("4002", "مردودات ومسموحات المبيعات", "income", "debit", "4000"),
        ("5000", "المصروفات", "expense", "debit", None),
        ("5001", "تكلفة البضاعة المباعة", "expense", "debit", "5000"),
        ("5100", "المصروفات التشغيلية", "expense", "debit", "5000"),
    )

    @staticmethod
    def ensure_default_accounts():
        created = []
        for code, name, account_type, normal_balance, parent_code in AccountingService.DEFAULT_ACCOUNTS:
            account = Account.query.filter_by(code=code).first()
            if account is None:
                parent = Account.query.filter_by(code=parent_code).first() if parent_code else None
                account = Account(
                    code=code,
                    name=name,
                    account_type=account_type,
                    normal_balance=normal_balance,
                    parent_id=parent.id if parent else None,
                    is_active=True,
                )
                db.session.add(account)
                db.session.flush()
                created.append(code)
            elif not account.is_active:
                account.is_active = True

        from app.modules.treasury.models import Cashbox, BankAccount, WalletAccount
        from app.modules.treasury.services import TreasuryService

        for cashbox in Cashbox.query.filter_by(is_active=True).all():
            if cashbox.account_id is None:
                cashbox.account_id = TreasuryService._destination_account_id("cashbox", cashbox.id)

        for bank in BankAccount.query.filter_by(is_active=True).all():
            if bank.account_id is None:
                bank.account_id = TreasuryService._destination_account_id("bank", bank.id)

        for wallet in WalletAccount.query.filter_by(is_active=True).all():
            if wallet.account_id is None:
                wallet.account_id = TreasuryService._destination_account_id("wallet", wallet.id)

        db.session.commit()
        return created

    @staticmethod
    def decimal(value, field_name):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise AccountingError(f"قيمة {field_name} غير صحيحة")
        if amount < 0:
            raise AccountingError(f"قيمة {field_name} لا يمكن أن تكون سالبة")
        return amount

    @staticmethod
    def create_entry(reference, description, source_type, source_id, lines, created_by_id):
        existing = JournalEntry.query.filter_by(source_type=source_type, source_id=source_id).first()
        if existing:
            return existing

        entry = JournalEntry(
            reference=reference,
            description=description,
            source_type=source_type,
            source_id=source_id,
            status="draft",
            created_by_id=created_by_id,
        )
        db.session.add(entry)
        db.session.flush()

        debit_total = Decimal("0")
        credit_total = Decimal("0")
        for line in lines:
            debit = AccountingService.decimal(line.get("debit", "0"), "مدين")
            credit = AccountingService.decimal(line.get("credit", "0"), "دائن")
            if (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
                raise AccountingError("يجب أن يحتوي سطر القيد على مدين أو دائن فقط")

            account = db.session.get(Account, int(line["account_id"] or 0))
            if account is None or not account.is_active:
                raise AccountingError("حساب القيد غير موجود أو غير نشط")

            db.session.add(JournalEntryLine(
                journal_entry_id=entry.id,
                account_id=account.id,
                debit_amount=debit,
                credit_amount=credit,
                description=line.get("description"),
            ))
            debit_total += debit
            credit_total += credit

        if debit_total != credit_total:
            raise AccountingError("القيد غير متوازن: إجمالي المدين لا يساوي إجمالي الدائن")
        if debit_total == 0:
            raise AccountingError("لا يمكن اعتماد قيد بقيمة صفر")

        return entry

    @staticmethod
    def approve_entry(entry, approved_by_id, commit=True):
        if entry.status == "approved":
            return entry
        if entry.status == "reversed":
            raise AccountingError("لا يمكن اعتماد قيد معكوس")

        debit_total = sum((line.debit_amount for line in entry.lines), Decimal("0"))
        credit_total = sum((line.credit_amount for line in entry.lines), Decimal("0"))
        if debit_total != credit_total:
            raise AccountingError("القيد غير متوازن")
        if not entry.lines:
            raise AccountingError("لا يمكن اعتماد قيد بلا أسطر")

        entry.status = "approved"
        entry.approved_by_id = approved_by_id
        entry.approved_at = datetime.now(timezone.utc)
        if commit:
            db.session.commit()
        return entry

    @staticmethod
    def reverse_entry(entry, approved_by_id, reason, commit=True):
        if entry.status == "draft":
            raise AccountingError("لا يمكن عكس قيد مسودة؛ احذفه قبل الاعتماد")

        existing = JournalEntry.query.filter_by(reversal_of_id=entry.id).first()
        if existing:
            return existing

        reversal = JournalEntry(
            reference=f"REV-{entry.reference}",
            description=reason or f"قيد عكس {entry.reference}",
            source_type="journal_reversal",
            source_id=entry.id,
            status="approved",
            reversal_of_id=entry.id,
            created_by_id=approved_by_id,
            approved_by_id=approved_by_id,
            approved_at=datetime.now(timezone.utc),
        )
        db.session.add(reversal)
        db.session.flush()

        for line in entry.lines:
            db.session.add(JournalEntryLine(
                journal_entry_id=reversal.id,
                account_id=line.account_id,
                debit_amount=line.credit_amount,
                credit_amount=line.debit_amount,
                description=reason or f"عكس {line.description or entry.reference}",
            ))

        entry.status = "reversed"
        if commit:
            db.session.commit()
        return reversal

    @staticmethod
    def general_ledger(account_id=None, date_from=None, date_to=None):
        query = db.session.execute(
            select(JournalEntryLine).join(JournalEntry).where(JournalEntry.status == "approved")
        ).scalars()
        rows = []
        running = Decimal("0")
        for line in query:
            if account_id and line.account_id != account_id:
                continue
            if date_from and line.journal_entry.entry_date.date() < date_from:
                continue
            if date_to and line.journal_entry.entry_date.date() > date_to:
                continue
            account = line.account
            net = line.debit_amount - line.credit_amount
            if account.normal_balance == "credit":
                net = line.credit_amount - line.debit_amount
            running += net
            rows.append({"line": line, "running_balance": running})
        return rows

    @staticmethod
    def trial_balance(date_to=None):
        accounts = Account.query.filter_by(is_active=True).order_by(Account.code.asc()).all()
        rows = []
        for account in accounts:
            debit = Decimal("0")
            credit = Decimal("0")
            for line in account.journal_lines:
                if line.journal_entry.status != "approved":
                    continue
                if date_to and line.journal_entry.entry_date.date() > date_to:
                    continue
                debit += line.debit_amount
                credit += line.credit_amount
            if debit or credit:
                rows.append({
                    "account": account,
                    "debit": debit,
                    "credit": credit,
                    "balance": debit - credit if account.normal_balance == "debit" else credit - debit,
                })
        return rows
