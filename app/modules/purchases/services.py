from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.accounting.models import Account, JournalEntry
from app.modules.accounting.services import AccountingService
from app.modules.inventory.models import StockBalance, StockMovement
from app.modules.inventory.services import InventoryError, InventoryService
from app.modules.products.models import Product
from app.modules.purchases.models import (
    GoodsReceiving,
    PurchaseInvoice,
    PurchaseOrder,
    PurchaseReturn,
    PurchaseReturnLine,
    PurchasePriceHistory,
    SupplierPayment,
    SupplierPaymentAllocation,
)
from app.modules.suppliers.models import Supplier, SupplierTransaction
from app.modules.treasury.services import TreasuryError, TreasuryService


class PurchaseError(ValueError):
    pass


class PurchaseService:
    @staticmethod
    def create_invoice_accounting_entry(invoice, approved_by_id):
        existing = JournalEntry.query.filter_by(
            source_type="purchase_invoice",
            source_id=invoice.id,
        ).first()
        if existing:
            return existing

        inventory_account = Account.query.filter_by(code="1301").first()
        supplier_account = Account.query.filter_by(code="2101").first()
        if inventory_account is None or supplier_account is None:
            raise PurchaseError("حسابات المخزون أو الموردين غير معرفة في دليل الحسابات")

        entry = AccountingService.create_entry(
            reference=f"PINV-{invoice.reference}",
            description=f"فاتورة مشتريات {invoice.reference}",
            source_type="purchase_invoice",
            source_id=invoice.id,
            lines=(
                {
                    "account_id": inventory_account.id,
                    "debit": invoice.total_amount,
                    "credit": 0,
                    "description": "إضافة بضاعة للمخزون",
                },
                {
                    "account_id": supplier_account.id,
                    "debit": 0,
                    "credit": invoice.total_amount,
                    "description": "ذمة المورد",
                },
            ),
            created_by_id=approved_by_id,
        )
        return AccountingService.approve_entry(entry, approved_by_id, commit=False)

    @staticmethod
    def decimal(value, field_name, allow_zero=True):
        try:
            amount = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise PurchaseError(f"قيمة {field_name} غير صحيحة")
        if amount < 0 or (not allow_zero and amount == 0):
            raise PurchaseError(f"قيمة {field_name} غير مسموح بها")
        return amount

    @staticmethod
    def approve_order(order, approved_by_id):
        if order.status != "draft":
            raise PurchaseError("لا يمكن اعتماد طلب شراء غير مسودة")
        if not order.items:
            raise PurchaseError("طلب الشراء لا يحتوي على أصناف")

        invoice = PurchaseInvoice.query.filter_by(purchase_order_id=order.id).first()
        if invoice is not None:
            order.status = "approved"
            order.approved_at = datetime.now(timezone.utc)
            PurchaseService.approve_invoice(invoice, approved_by_id)
            return order

        order.status = "approved"
        order.approved_at = datetime.now(timezone.utc)
        PurchaseService._receive_order_items(order, approved_by_id)
        db.session.commit()
        return order

    @staticmethod
    def receive_order_remaining(order, received_by_id):
        if order.status != "approved":
            raise PurchaseError("يجب اعتماد طلب الشراء أولًا")
        received_count = PurchaseService._receive_order_items(order, received_by_id)
        if received_count == 0:
            raise PurchaseError("لا توجد كميات متبقية لاستلامها")
        db.session.commit()
        return received_count

    @staticmethod
    def _receive_order_items(order, received_by_id):
        received_count = 0
        for item in order.items:
            remaining_quantity = item.quantity - item.received_quantity
            if remaining_quantity <= 0:
                continue

            base_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                remaining_quantity,
            )
            InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=order.warehouse_id,
                unit_id=item.unit_id,
                quantity=remaining_quantity,
                direction="in",
                movement_type="purchase_receipt",
                source_type="purchase_order",
                source_id=order.id,
                created_by_id=received_by_id,
                idempotency_key=f"purchase-order:{order.reference}:{item.id}",
                notes=f"استلام طلب شراء {order.reference}",
            )
            item.received_quantity += remaining_quantity
            PurchaseService.update_weighted_average_cost(
                product=item.product,
                received_base_quantity=base_quantity,
                unit_cost=item.unit_cost,
                unit=item.unit,
            )
            received_count += 1

        return received_count

    @staticmethod
    def approve_invoice(invoice, approved_by_id):
        if invoice.status != "draft":
            raise PurchaseError("لا يمكن اعتماد فاتورة غير مسودة")
        if not invoice.items:
            raise PurchaseError("فاتورة الشراء لا تحتوي على أصناف")

        invoice.status = "approved"
        invoice.approved_at = datetime.now(timezone.utc)
        if invoice.purchase_order is not None:
            invoice.purchase_order.status = "approved"
            invoice.purchase_order.approved_at = invoice.approved_at

        PurchaseService._receive_invoice_items(invoice, approved_by_id)
        PurchaseService.create_invoice_accounting_entry(invoice, approved_by_id)

        transaction = SupplierTransaction.query.filter_by(
            source_type="purchase_invoice",
            source_id=invoice.id,
            transaction_type="invoice",
        ).first()
        if transaction is None:
            db.session.add(SupplierTransaction(
                supplier_id=invoice.supplier_id,
                reference=invoice.reference,
                transaction_type="invoice",
                source_type="purchase_invoice",
                source_id=invoice.id,
                debit_amount=Decimal("0"),
                credit_amount=invoice.total_amount,
                description="اعتماد فاتورة مشتريات",
                created_by_id=approved_by_id,
            ))
        if invoice.paid_amount > 0 and invoice.treasury_voucher_id is None:
            if invoice.payment_method is None or not any((
                invoice.cashbox_id,
                invoice.bank_account_id,
                invoice.wallet_account_id,
            )):
                raise PurchaseError("حدد حساب دفع الفاتورة وطريقة الدفع قبل اعتمادها")
            payment = SupplierPayment(
                reference=f"PAY-{invoice.reference}",
                supplier_id=invoice.supplier_id,
                purchase_invoice_id=invoice.id,
                amount=invoice.paid_amount,
                payment_method=invoice.payment_method,
                cashbox_id=invoice.cashbox_id,
                bank_account_id=invoice.bank_account_id,
                wallet_account_id=invoice.wallet_account_id,
                status="draft",
                notes="دفعة مسجلة مع اعتماد فاتورة المشتريات",
                created_by_id=approved_by_id,
            )
            db.session.add(payment)
            db.session.flush()
            PurchaseService.create_payment(payment, approved_by_id, update_invoice=False, commit=False)
            invoice.treasury_voucher_id = payment.treasury_voucher_id
            if invoice.paid_amount == invoice.total_amount:
                invoice.status = "paid"
        db.session.commit()
        return invoice

    @staticmethod
    def receive_invoice_remaining(invoice, received_by_id):
        if invoice.status != "approved":
            raise PurchaseError("يجب اعتماد فاتورة المشتريات أولًا")
        received_count = PurchaseService._receive_invoice_items(invoice, received_by_id)
        if received_count == 0:
            raise PurchaseError("لا توجد كميات متبقية لاستلامها")
        db.session.commit()
        return received_count

    @staticmethod
    def _receive_invoice_items(invoice, received_by_id):
        received_count = 0
        for item in invoice.items:
            remaining_quantity = item.quantity - item.received_quantity
            if remaining_quantity <= 0:
                continue

            order_item = item.purchase_order_item
            order_movement = None
            if order_item is not None:
                order_movement = StockMovement.query.filter_by(
                    idempotency_key=f"purchase-order:{order_item.purchase_order.reference}:{order_item.id}",
                ).first()
            if order_movement is not None:
                item.received_quantity += remaining_quantity
                db.session.add(PurchasePriceHistory(
                    product_id=item.product_id,
                    supplier_id=invoice.supplier_id,
                    unit_id=item.unit_id,
                    unit_cost=item.unit_cost,
                    purchase_invoice_id=invoice.id,
                ))
                received_count += 1
                continue

            base_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                remaining_quantity,
            )
            InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=invoice.warehouse_id,
                unit_id=item.unit_id,
                quantity=remaining_quantity,
                direction="in",
                movement_type="purchase_receipt",
                source_type="purchase_invoice",
                source_id=invoice.id,
                created_by_id=received_by_id,
                idempotency_key=f"purchase-invoice:{invoice.reference}:{item.id}",
                notes=f"استلام فاتورة شراء {invoice.reference}",
            )

            if order_item:
                if order_item.received_quantity + remaining_quantity > order_item.quantity:
                    raise PurchaseError("كمية الفاتورة تتجاوز الكمية المتبقية في طلب الشراء")
                order_item.received_quantity += remaining_quantity

            item.received_quantity += remaining_quantity
            PurchaseService.update_weighted_average_cost(
                product=item.product,
                received_base_quantity=base_quantity,
                unit_cost=item.unit_cost,
                unit=item.unit,
            )
            db.session.add(PurchasePriceHistory(
                product_id=item.product_id,
                supplier_id=invoice.supplier_id,
                unit_id=item.unit_id,
                unit_cost=item.unit_cost,
                purchase_invoice_id=invoice.id,
            ))
            received_count += 1

        return received_count

    @staticmethod
    def approve_receiving(receiving, approved_by_id):
        if receiving.status != "draft":
            return receiving

        invoice = receiving.purchase_invoice
        if invoice.status != "approved":
            raise PurchaseError("يجب اعتماد فاتورة المشتريات قبل الاستلام")
        if receiving.warehouse_id != invoice.warehouse_id:
            raise PurchaseError("يجب استلام الأصناف في المخزن المحدد بالفاتورة")

        for line in receiving.lines:
            item = line.purchase_invoice_item
            if item.purchase_invoice_id != invoice.id:
                raise PurchaseError("أحد أصناف الاستلام لا ينتمي إلى فاتورة الشراء")
            remaining = item.quantity - item.received_quantity
            if line.quantity <= 0:
                raise PurchaseError("كمية الاستلام يجب أن تكون أكبر من صفر")
            if line.quantity > remaining:
                raise PurchaseError("كمية الاستلام تتجاوز الكمية المتبقية بالفاتورة")

            base_quantity = InventoryService.get_base_quantity(
                item.product_id,
                item.unit_id,
                line.quantity,
            )

            movement = InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=receiving.warehouse_id,
                unit_id=item.unit_id,
                quantity=line.quantity,
                direction="in",
                movement_type="purchase_receipt",
                source_type="goods_receiving",
                source_id=receiving.id,
                created_by_id=approved_by_id,
                idempotency_key=f"goods-receiving:{receiving.reference}:{item.id}",
                notes=f"استلام فاتورة {invoice.reference}",
            )

            item.received_quantity += line.quantity

            if item.purchase_order_item:
                item.purchase_order_item.received_quantity += line.quantity

            PurchaseService.update_weighted_average_cost(
                product=item.product,
                received_base_quantity=base_quantity,
                unit_cost=item.unit_cost,
                unit=item.unit,
            )

            db.session.add(PurchasePriceHistory(
                product_id=item.product_id,
                supplier_id=invoice.supplier_id,
                unit_id=item.unit_id,
                unit_cost=item.unit_cost,
                purchase_invoice_id=invoice.id,
            ))

        receiving.status = "posted"
        receiving.received_at = datetime.now(timezone.utc)
        db.session.commit()
        return receiving

    @staticmethod
    def update_weighted_average_cost(product, received_base_quantity, unit_cost, unit):
        total_quantity = Decimal("0")
        for balance in db.session.execute(
            select(StockBalance).where(StockBalance.product_id == product.id)
        ).scalars():
            total_quantity += balance.available_quantity

        old_quantity = total_quantity - received_base_quantity
        if old_quantity < 0:
            old_quantity = Decimal("0")

        old_average = product.cost_price or Decimal("0")
        base_cost = unit_cost
        if unit.id != product.base_unit_id:
            product_unit = next((pu for pu in product.product_units if pu.unit_id == unit.id), None)
            if product_unit:
                base_cost = unit_cost / product_unit.conversion_factor

        if total_quantity > 0:
            product.cost_price = ((old_quantity * old_average) + (received_base_quantity * base_cost)) / total_quantity
        else:
            product.cost_price = base_cost

    @staticmethod
    def approve_return(purchase_return, approved_by_id):
        if purchase_return.status != "draft":
            raise PurchaseError("لا يمكن اعتماد مرتجع غير مسودة")
        if not purchase_return.lines:
            raise PurchaseError("مرتجع المشتريات لا يحتوي على أصناف")

        invoice = purchase_return.purchase_invoice
        for line in purchase_return.lines:
            item = line.purchase_invoice_item
            if item.purchase_invoice_id != invoice.id:
                raise PurchaseError("أحد أصناف المرتجع لا ينتمي إلى الفاتورة الأصلية")
            already_returned = sum(
                (return_line.quantity for return_line in PurchaseReturnLine.query.join(PurchaseReturn).filter(
                    PurchaseReturnLine.purchase_invoice_item_id == item.id,
                    PurchaseReturn.status == "approved",
                ).all()),
                Decimal("0"),
            )
            available_return = item.received_quantity - already_returned
            if line.quantity > available_return:
                raise PurchaseError("كمية المرتجع تتجاوز الكمية المستلمة المتاحة")

            InventoryService.post_movement(
                product_id=item.product_id,
                warehouse_id=purchase_return.warehouse_id,
                unit_id=item.unit_id,
                quantity=line.quantity,
                direction="out",
                movement_type="purchase_return",
                source_type="purchase_return",
                source_id=purchase_return.id,
                created_by_id=approved_by_id,
                idempotency_key=f"purchase-return:{purchase_return.reference}:{item.id}",
                notes=purchase_return.reason,
            )

        purchase_return.total_amount = sum(
            (line.quantity * line.unit_cost for line in purchase_return.lines),
            Decimal("0"),
        )
        purchase_return.status = "approved"
        purchase_return.approved_at = datetime.now(timezone.utc)

        db.session.add(SupplierTransaction(
            supplier_id=invoice.supplier_id,
            reference=purchase_return.reference,
            transaction_type="purchase_return",
            source_type="purchase_return",
            source_id=purchase_return.id,
            debit_amount=purchase_return.total_amount,
            credit_amount=Decimal("0"),
            description="اعتماد مرتجع مشتريات",
            created_by_id=approved_by_id,
        ))

        original_entry = JournalEntry.query.filter_by(source_type="purchase_invoice", source_id=invoice.id).first()
        if original_entry:
            AccountingService.reverse_entry(original_entry, approved_by_id, f"عكس فاتورة شراء لمرتجع {purchase_return.reference}")
        db.session.commit()
        return purchase_return

    @staticmethod
    def create_payment(payment, approved_by_id, update_invoice=True, commit=True):
        existing = SupplierTransaction.query.filter_by(
            source_type="supplier_payment",
            source_id=payment.id,
            transaction_type="supplier_payment",
        ).first()
        if existing:
            return payment

        if payment.amount <= 0:
            raise PurchaseError("قيمة الدفع يجب أن تكون أكبر من صفر")
        try:
            payment.payment_method = TreasuryService.validate_payment_method(payment.payment_method)
        except TreasuryError as error:
            raise PurchaseError(str(error))

        invoice = payment.purchase_invoice
        if invoice:
            if invoice.supplier_id != payment.supplier_id:
                raise PurchaseError("المورد المحدد لا يطابق مورد الفاتورة")
            if invoice.status not in ("approved", "paid"):
                raise PurchaseError("يجب اعتماد فاتورة المشتريات قبل سدادها")
            if update_invoice:
                unpaid = invoice.total_amount - invoice.paid_amount
                if payment.amount > unpaid:
                    raise PurchaseError("قيمة الدفعة تتجاوز رصيد الفاتورة")
                invoice.paid_amount += payment.amount
                if invoice.paid_amount == invoice.total_amount:
                    invoice.status = "paid"
            elif payment.amount > invoice.paid_amount:
                raise PurchaseError("الدفعة المسجلة تتجاوز المبلغ المدفوع في الفاتورة")
            elif invoice.paid_amount == invoice.total_amount:
                invoice.status = "paid"

        db.session.flush()
        db.session.add(SupplierTransaction(
            supplier_id=payment.supplier_id,
            reference=payment.reference,
            transaction_type="supplier_payment",
            source_type="supplier_payment",
            source_id=payment.id,
            debit_amount=payment.amount,
            credit_amount=Decimal("0"),
            description=f"سند دفع مورد - {payment.payment_method}",
            created_by_id=approved_by_id,
        ))
        from app.modules.treasury.models import TreasuryVoucher
        voucher = TreasuryVoucher(
            reference=f"SUP-PAY-{payment.reference}",
            voucher_type="payment",
            party_type="supplier",
            party_id=payment.supplier_id,
            cashbox_id=payment.cashbox_id,
            bank_account_id=payment.bank_account_id,
            wallet_account_id=payment.wallet_account_id,
            payment_method=payment.payment_method,
            amount=payment.amount,
            status="draft",
            description=f"سداد للمورد {payment.supplier.name}",
            created_by_id=approved_by_id,
        )
        db.session.add(voucher)
        db.session.flush()
        TreasuryService.approve_voucher(voucher, approved_by_id, commit=False)
        payment.treasury_voucher_id = voucher.id
        payment.status = "approved"
        if commit:
            db.session.commit()
        return payment

    @staticmethod
    def register_supplier_payment(
        supplier,
        amount_value,
        destination,
        payment_method,
        notes,
        created_by_id,
    ):
        try:
            amount = PurchaseService.decimal(amount_value, "الدفعة", allow_zero=False)
        except PurchaseError as error:
            raise PurchaseError(str(error))

        locked_supplier = Supplier.query.filter_by(id=supplier.id).with_for_update().first()
        if locked_supplier is None or not locked_supplier.is_active:
            raise PurchaseError("المورد غير موجود أو غير نشط")

        balance_before = db.session.query(
            func.coalesce(
                func.sum(SupplierTransaction.credit_amount - SupplierTransaction.debit_amount),
                0,
            )
        ).filter(SupplierTransaction.supplier_id == supplier.id).scalar()
        balance_before = Decimal(str(balance_before or "0"))
        if balance_before <= 0:
            raise PurchaseError("لا يوجد رصيد مستحق للمورد")
        if amount > balance_before:
            raise PurchaseError(f"مبلغ الدفعة يتجاوز الرصيد المستحق ({balance_before})")

        destination_fields = TreasuryService.destination_fields(destination)
        try:
            payment_method = TreasuryService.validate_payment_method(payment_method or "cash")
        except TreasuryError as error:
            raise PurchaseError(str(error))

        invoices = PurchaseInvoice.query.filter(
            PurchaseInvoice.supplier_id == supplier.id,
            PurchaseInvoice.status.in_(("approved", "paid")),
            PurchaseInvoice.total_amount > PurchaseInvoice.paid_amount,
        ).order_by(
            PurchaseInvoice.created_at.asc(),
            PurchaseInvoice.id.asc(),
        ).with_for_update().all()

        payment = SupplierPayment(
            reference=f"TMP-{uuid4().hex}",
            supplier_id=supplier.id,
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_before - amount,
            **destination_fields,
            payment_method=payment_method,
            notes=(notes or "").strip() or None,
            created_by_id=created_by_id,
        )
        db.session.add(payment)
        db.session.flush()
        payment.reference = f"SPAY-{datetime.now().strftime('%Y%m%d')}-{payment.id:06d}"

        remaining = amount
        allocations = []
        for invoice in invoices:
            if remaining <= 0:
                break
            due = invoice.total_amount - invoice.paid_amount
            applied = min(remaining, due)
            if applied <= 0:
                continue
            invoice.paid_amount += applied
            if invoice.paid_amount == invoice.total_amount:
                invoice.status = "paid"
            allocations.append(SupplierPaymentAllocation(
                payment_id=payment.id,
                purchase_invoice_id=invoice.id,
                amount=applied,
            ))
            remaining -= applied

        db.session.add_all(allocations)
        if len(allocations) == 1 and allocations[0].amount == amount:
            payment.purchase_invoice_id = allocations[0].purchase_invoice_id

        try:
            PurchaseService.create_payment(
                payment,
                created_by_id,
                update_invoice=False,
                commit=False,
            )
            db.session.commit()
        except (PurchaseError, TreasuryError, IntegrityError) as error:
            db.session.rollback()
            if isinstance(error, IntegrityError):
                raise PurchaseError("تعذر تسجيل دفعة المورد بسبب تعارض في البيانات")
            raise
        return payment
