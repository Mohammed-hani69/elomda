from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone

from sqlalchemy import select

from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.accounting.services import AccountingService
from app.modules.customers.models import CustomerTransaction
from app.modules.inventory.models import StockBalance, StockMovement
from app.modules.inventory.services import InventoryError, InventoryService
from app.document_rules import DocumentRules
from app.modules.sales.models import (
    CustomerPayment,
    CustomerPaymentAllocation,
    CustomerPaymentAllocation,
    SalesInvoice,
    SalesReturn,
    SalesReturnLine,
)


class SalesError(ValueError):
    pass


class SalesService:
    @staticmethod
    def invoice_journal_source(invoice, version=None):
        version = version if version is not None else invoice.approval_version
        return "sales_invoice" if version == 1 else f"sales_invoice_approval_{version}"
    @staticmethod
    def invoice_stock_movement_key(invoice, item):
        key = f"sales-invoice:{invoice.reference}:{item.id}"
        if invoice.stock_version > 0:
            key = f"{key}:revision:{invoice.stock_version}"
        return key

    @staticmethod
    def create_invoice_accounting_entry(invoice, approved_by_id):
        existing = JournalEntry.query.filter_by(
            source_type=SalesService.invoice_journal_source(invoice),
            source_id=invoice.id,
        ).first()
        if existing:
            return existing

        customer_account = Account.query.filter_by(code="1201").first()
        revenue_account = Account.query.filter_by(code="4001").first()
        cogs_account = Account.query.filter_by(code="5001").first()
        inventory_account = Account.query.filter_by(code="1301").first()
        if not all((customer_account, revenue_account, cogs_account, inventory_account)):
            raise SalesError("حسابات العملاء والمبيعات وتكلفة البضاعة والمخزون غير معرفة")

        invoice_entry = AccountingService.create_entry(
            reference=f"SINV-{invoice.reference}",
            description=f"فاتورة مبيعات {invoice.reference}",
            source_type="sales_invoice",
            source_id=invoice.id,
            lines=(
                {
                    "account_id": customer_account.id,
                    "debit": invoice.total_amount,
                    "credit": 0,
                    "description": "ذمة العميل",
                },
                {
                    "account_id": revenue_account.id,
                    "debit": 0,
                    "credit": invoice.total_amount,
                    "description": "إيراد المبيعات",
                },
            ),
            created_by_id=approved_by_id,
        )
        AccountingService.approve_entry(invoice_entry, approved_by_id, commit=False)

        if invoice.cost_total > 0:
            cogs_entry = AccountingService.create_entry(
                reference=f"COGS-{invoice.reference}",
                description=f"تكلفة بضاعة فاتورة مبيعات {invoice.reference}",
                source_type=f"{SalesService.invoice_journal_source(invoice)}_cogs",
                source_id=invoice.id,
                lines=(
                    {
                        "account_id": cogs_account.id,
                        "debit": invoice.cost_total,
                        "credit": 0,
                        "description": "تكلفة البضاعة المباعة",
                    },
                    {
                        "account_id": inventory_account.id,
                        "debit": 0,
                        "credit": invoice.cost_total,
                        "description": "خفض المخزون",
                    },
                ),
                created_by_id=approved_by_id,
            )
            AccountingService.approve_entry(cogs_entry, approved_by_id, commit=False)

        return invoice_entry

    @staticmethod
    def decimal(value, field_name, allow_zero=True):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise SalesError(f"قيمة {field_name} غير صحيحة")
        if amount < 0 or (not allow_zero and amount == 0):
            raise SalesError(f"قيمة {field_name} غير مسموح بها")
        return amount

    @staticmethod
    def deduct_invoice_stock(invoice, user_id):
        if not invoice.items:
            raise SalesError("فاتورة البيع لا تحتوي على أصناف")

        for item in invoice.items:
            if item.quantity <= 0:
                raise SalesError("كمية المبيعات يجب أن تكون أكبر من صفر")

            idempotency_key = SalesService.invoice_stock_movement_key(invoice, item)
            existing_movement = StockMovement.query.filter_by(
                idempotency_key=idempotency_key,
            ).first()
            if existing_movement is not None:
                continue

            base_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                item.quantity,
            )
            balance = db.session.execute(
                select(StockBalance).where(
                    StockBalance.product_id == item.product_id,
                    StockBalance.warehouse_id == invoice.warehouse_id,
                ).with_for_update()
            ).scalar_one_or_none()
            available = balance.available_quantity if balance else Decimal("0")
            if available < base_quantity:
                raise SalesError(f"الكمية غير متاحة للمنتج: {item.product.name}")

            InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=invoice.warehouse_id,
                unit_id=item.unit_id,
                quantity=item.quantity,
                direction="out",
                movement_type="sale",
                source_type="sales_invoice",
                source_id=invoice.id,
                created_by_id=user_id,
                idempotency_key=idempotency_key,
                notes=f"خصم عند إنشاء فاتورة بيع {invoice.reference}",
            )

    @staticmethod
    def reverse_draft_invoice_stock(invoice, user_id):
        if invoice.status != "draft":
            raise SalesError("يمكن تعديل أو حذف فواتير البيع المسودة فقط")
        if (
            CustomerPayment.query.filter_by(sales_invoice_id=invoice.id).first()
            or CustomerPaymentAllocation.query.filter_by(sales_invoice_id=invoice.id).first()
            or SalesReturn.query.filter_by(sales_invoice_id=invoice.id).first()
            or CustomerTransaction.query.filter_by(
                source_type="sales_invoice",
                source_id=invoice.id,
            ).first()
            or JournalEntry.query.filter(
                JournalEntry.source_id == invoice.id,
                JournalEntry.source_type.in_(("sales_invoice", "sales_invoice_cogs")),
            ).first()
        ):
            raise SalesError("لا يمكن تعديل أو حذف الفاتورة لارتباطها بحركة مالية أو مرتجع")
        for item in invoice.items:
            movement = StockMovement.query.filter_by(
                idempotency_key=SalesService.invoice_stock_movement_key(invoice, item),
            ).first()
            if movement is None:
                continue
            if StockMovement.query.filter_by(reversal_of_id=movement.id).first():
                raise SalesError("سبق عكس حركة مخزون لهذه المسودة")
            InventoryService.reverse_movement(
                movement,
                user_id,
                f"استعادة مخزون مسودة فاتورة بيع {invoice.reference}",
            )

    @staticmethod
    def delete_draft_invoice(invoice, user_id):
        if invoice.status != "draft":
            raise SalesError("لا يمكن حذف فاتورة بيع معتمدة؛ استخدم إجراء الإلغاء")
        if (
            CustomerPayment.query.filter_by(sales_invoice_id=invoice.id).first()
            or CustomerPaymentAllocation.query.filter_by(sales_invoice_id=invoice.id).first()
            or SalesReturn.query.filter_by(sales_invoice_id=invoice.id).first()
            or JournalEntry.query.filter(
                JournalEntry.source_id == invoice.id,
                JournalEntry.source_type.in_(("sales_invoice", "sales_invoice_cogs")),
            ).first()
        ):
            raise SalesError("لا يمكن حذف الفاتورة لارتباطها بحركة مالية أو مرتجع")

        SalesService.reverse_draft_invoice_stock(invoice, user_id)
        for item in invoice.items:
            db.session.delete(item)
        db.session.delete(invoice)
        db.session.commit()

    @staticmethod
    def approve_invoice(invoice, approved_by_id, commit=True):
        if not DocumentRules.can_approve(invoice.status):
            raise SalesError("لا يمكن اعتماد فاتورة بيع غير مسودة")
        invoice.approval_version += 1
        invoice.approval_version += 1
        if invoice.status != "draft":
            raise SalesError("لا يمكن اعتماد فاتورة بيع غير مسودة")
        if not invoice.items:
            raise SalesError("فاتورة البيع لا تحتوي على أصناف")

        SalesService.deduct_invoice_stock(invoice, approved_by_id)
        cost_total = Decimal("0")
        for item in invoice.items:
            base_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                item.quantity,
            )

            base_cost = item.product.cost_price or Decimal("0")
            item.unit_cost = base_cost
            item.cost_total = base_quantity * base_cost
            cost_total += item.cost_total

            if item.sales_order_item:
                item.sales_order_item.invoiced_quantity += item.quantity

        invoice.status = "approved"
        invoice.approved_at = datetime.now(timezone.utc)
        invoice.cost_total = cost_total
        invoice.gross_profit = invoice.total_amount - cost_total
        SalesService.create_invoice_accounting_entry(invoice, approved_by_id)

        if invoice.payment_type == "cash" and invoice.paid_amount < invoice.total_amount:
            raise SalesError("يجب أن تغطي دفعة الفاتورة النقدية إجماليها")
        if invoice.paid_amount > invoice.total_amount:
            raise SalesError("المدفوع لا يمكن أن يتجاوز إجمالي الفاتورة")

        existing = CustomerTransaction.query.filter_by(
            source_type="sales_invoice",
            source_id=invoice.id,
            transaction_type="invoice",
        ).first()
        if existing is None:
            db.session.add(CustomerTransaction(
                customer_id=invoice.customer_id,
                reference=invoice.reference,
                transaction_type="invoice",
                source_type="sales_invoice",
                source_id=invoice.id,
                debit_amount=invoice.total_amount,
                credit_amount=Decimal("0"),
                description="اعتماد فاتورة مبيعات",
                created_by_id=approved_by_id,
            ))

        if invoice.paid_amount > 0:
            existing_payment = CustomerTransaction.query.filter_by(
                source_type="sales_invoice",
                source_id=invoice.id,
                transaction_type="payment",
            ).first()
            if existing_payment is None:
                db.session.add(CustomerTransaction(
                    customer_id=invoice.customer_id,
                    reference=invoice.reference,
                    transaction_type="payment",
                    source_type=SalesService.invoice_journal_source(invoice),
                    source_id=invoice.id,
                    debit_amount=Decimal("0"),
                    credit_amount=invoice.paid_amount,
                    description="دفعة فاتورة مبيعات",
                    created_by_id=approved_by_id,
                ))

        if invoice.paid_amount == invoice.total_amount:
            invoice.status = "paid"

        if invoice.paid_amount > 0:
            if invoice.treasury_voucher_id is None:
                if invoice.payment_method is None or not any((
                    invoice.cashbox_id,
                    invoice.bank_account_id,
                    invoice.wallet_account_id,
                )):
                    raise SalesError("حدد حساب استلام الدفعة وطريقتها قبل اعتماد الفاتورة")
                from app.modules.treasury.models import TreasuryVoucher
                from app.modules.treasury.services import TreasuryService

                voucher = TreasuryVoucher(
                    reference=f"SALE-{invoice.reference}",
                    voucher_type="receipt",
                    party_type="customer",
                    party_id=invoice.customer_id,
                    invoice_type="sales_invoice_initial_payment",
                    invoice_id=invoice.id,
                    cashbox_id=invoice.cashbox_id,
                    bank_account_id=invoice.bank_account_id,
                    wallet_account_id=invoice.wallet_account_id,
                    payment_method=invoice.payment_method,
                    amount=invoice.paid_amount,
                    status="draft",
                    description=f"تحصيل دفعة فاتورة بيع {invoice.reference}",
                    created_by_id=approved_by_id,
                )
                db.session.add(voucher)
                db.session.flush()
                TreasuryService.approve_voucher(voucher, approved_by_id, commit=False)
                invoice.treasury_voucher_id = voucher.id

        if commit:
            db.session.commit()
        return invoice

    @staticmethod
    def create_payment(payment, approved_by_id):
        existing = CustomerTransaction.query.filter_by(
            source_type="customer_payment",
            source_id=payment.id,
            transaction_type="customer_payment",
        ).first()
        if existing:
            return payment

        if payment.amount <= 0:
            raise SalesError("قيمة التحصيل يجب أن تكون أكبر من صفر")

        invoice = payment.sales_invoice
        if invoice:
            if invoice.status not in ("approved", "paid"):
                raise SalesError("يجب اعتماد فاتورة المبيعات قبل التحصيل")
            unpaid = invoice.total_amount - invoice.paid_amount
            if payment.amount > unpaid:
                raise SalesError("قيمة التحصيل تتجاوز رصيد الفاتورة")
            invoice.paid_amount += payment.amount
            if invoice.paid_amount == invoice.total_amount:
                invoice.status = "paid"

        db.session.flush()
        db.session.add(CustomerTransaction(
            customer_id=payment.customer_id,
            reference=payment.reference,
            transaction_type="customer_payment",
            source_type="customer_payment",
            source_id=payment.id,
            debit_amount=Decimal("0"),
            credit_amount=payment.amount,
            description=f"تحصيل عميل - {payment.payment_method}",
            created_by_id=approved_by_id,
        ))
        db.session.commit()
        return payment

    @staticmethod
    def approve_return(purchase_return, approved_by_id):
        if purchase_return.status != "draft":
            raise SalesError("لا يمكن اعتماد مرتجع بيع غير مسودة")

        invoice = purchase_return.sales_invoice
        total = Decimal("0")
        for line in purchase_return.lines:
            item = line.sales_invoice_item
            if item.sales_invoice_id != invoice.id:
                raise SalesError("أحد أصناف المرتجع لا ينتمي إلى الفاتورة الأصلية")
            already_returned = sum(
                (return_line.quantity for return_line in SalesReturnLine.query.join(SalesReturn).filter(
                    SalesReturnLine.sales_invoice_item_id == item.id,
                    SalesReturn.status == "approved",
                ).all()),
                Decimal("0"),
            )
            available = item.quantity - already_returned
            if line.quantity > available:
                raise SalesError("كمية المرتجع تتجاوز كمية الفاتورة")

            if line.stock_condition == "good":
                InventoryService.post_movement(
                    product_id=item.product_id,
                    warehouse_id=purchase_return.warehouse_id,
                    unit_id=item.unit_id,
                    quantity=line.quantity,
                    direction="in",
                    movement_type="sales_return",
                    source_type="sales_return",
                    source_id=purchase_return.id,
                    created_by_id=approved_by_id,
                    idempotency_key=f"sales-return:{purchase_return.reference}:{item.id}",
                    notes=purchase_return.reason,
                )

            total += line.quantity * line.unit_price

        purchase_return.total_amount = total
        purchase_return.status = "approved"
        purchase_return.approved_at = datetime.now(timezone.utc)

        db.session.add(CustomerTransaction(
            customer_id=invoice.customer_id,
            reference=purchase_return.reference,
            transaction_type="sales_return",
            source_type="sales_return",
            source_id=purchase_return.id,
            debit_amount=Decimal("0"),
            credit_amount=total,
            description="اعتماد مرتجع مبيعات",
            created_by_id=approved_by_id,
        ))

        original_entry = JournalEntry.query.filter_by(
            source_type=SalesService.invoice_journal_source(invoice),
            source_id=invoice.id,
        ).first()
        if original_entry:
            AccountingService.reverse_entry(original_entry, approved_by_id, f"عكس فاتورة بيع لمرتجع {purchase_return.reference}")
        db.session.commit()
        return purchase_return

    @staticmethod
    def cancel_invoice(invoice, approved_by_id, reason, commit=True):
        if not DocumentRules.can_cancel(invoice.status):
            raise SalesError("لا يمكن إلغاء هذه الفاتورة")

        if CustomerPaymentAllocation.query.filter_by(sales_invoice_id=invoice.id).first():
            raise SalesError("لا يمكن إلغاء الفاتورة؛ توجد دفعة يدوية مخصصة لها")

        was_approved = invoice.status in ("approved", "paid")
        for item in invoice.items:
            original_movement = StockMovement.query.filter_by(
                idempotency_key=SalesService.invoice_stock_movement_key(invoice, item),
            ).first()
            if original_movement is None:
                continue
            InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=invoice.warehouse_id,
                unit_id=item.unit_id,
                quantity=item.quantity,
                direction="in",
                movement_type="sales_invoice_cancellation",
                source_type="sales_invoice_cancellation",
                source_id=invoice.id,
                created_by_id=approved_by_id,
                idempotency_key=f"sales-cancel:{invoice.reference}:{item.id}",
                notes=reason,
            )
            if was_approved and item.sales_order_item:
                item.sales_order_item.invoiced_quantity -= item.quantity

        invoice.status = "cancelled"
        invoice.cancelled_at = datetime.now(timezone.utc)

        if was_approved:
            for payment in CustomerPayment.query.filter_by(sales_invoice_id=invoice.id).with_for_update().all():
                if CustomerPaymentAllocation.query.filter_by(payment_id=payment.id).first():
                    raise SalesError("لا يمكن إلغاء الفاتورة؛ دفعتها مرتبطة بتخصيص يدوي متعدد الفواتير")
                voucher = payment.treasury_voucher
                if voucher is not None:
                    voucher_entry = JournalEntry.query.filter_by(
                        source_type="treasury_voucher",
                        source_id=voucher.id,
                    ).first()
                    if voucher_entry is not None:
                        AccountingService.reverse_entry(
                            voucher_entry,
                            approved_by_id,
                            f"إلغاء سند دفعة فاتورة مبيعات {invoice.reference}",
                            commit=False,
                        )
                    voucher.status = "cancelled"
                payment.status = "cancelled"
                payment_transaction = CustomerTransaction.query.filter_by(
                    source_type="customer_payment",
                    source_id=payment.id,
                    transaction_type="payment",
                ).first()
                if payment_transaction is None:
                    payment_transaction = CustomerTransaction.query.filter_by(
                        source_type=SalesService.invoice_journal_source(invoice),
                        source_id=invoice.id,
                        transaction_type="payment",
                    ).first()
                if payment_transaction is not None:
                    db.session.add(CustomerTransaction(
                        customer_id=payment.customer_id,
                        reference=f"REV-{payment.reference}",
                        transaction_type="payment_cancellation",
                        source_type="customer_payment_cancellation",
                        source_id=payment.id,
                        debit_amount=payment_transaction.credit_amount,
                        credit_amount=Decimal("0"),
                        description=f"عكس دفعة فاتورة مبيعات {invoice.reference}",
                        created_by_id=approved_by_id,
                    ))

            original_entry = JournalEntry.query.filter_by(
                source_type=SalesService.invoice_journal_source(invoice),
                source_id=invoice.id,
            ).first()
            if original_entry:
                AccountingService.reverse_entry(
                    original_entry,
                    approved_by_id,
                    f"إلغاء فاتورة مبيعات {invoice.reference}",
                    commit=False,
                )

            cogs_entry = JournalEntry.query.filter_by(
                source_type=f"{SalesService.invoice_journal_source(invoice)}_cogs",
                source_id=invoice.id,
            ).first()
            if cogs_entry:
                AccountingService.reverse_entry(
                    cogs_entry,
                    approved_by_id,
                    f"عكس تكلفة إلغاء فاتورة مبيعات {invoice.reference}",
                    commit=False,
                )

            db.session.add(CustomerTransaction(
                customer_id=invoice.customer_id,
                reference=invoice.reference,
                transaction_type="invoice_cancellation",
                source_type="sales_invoice_cancellation",
                source_id=invoice.id,
                debit_amount=Decimal("0"),
                credit_amount=invoice.total_amount,
                description=f"إلغاء فاتورة مبيعات: {reason}",
                created_by_id=approved_by_id,
            ))
        if commit:
            db.session.commit()
        return invoice
