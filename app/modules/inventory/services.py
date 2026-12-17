from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.inventory.models import (
    DamagedStock,
    OpeningBalance,
    OpeningBalanceLine,
    StockAdjustment,
    StockAdjustmentLine,
    StockBalance,
    StockMovement,
    Stocktake,
    StocktakeLine,
    StockTransfer,
    StockTransferLine,
)
from app.modules.products.models import Product, ProductUnit


class InventoryError(ValueError):
    pass


class InventoryService:
    @staticmethod
    def decimal_quantity(value):
        try:
            quantity = Decimal(str(value or "0"))
        except (InvalidOperation, ValueError, TypeError):
            raise InventoryError("الكمية غير صحيحة")
        if quantity <= 0:
            raise InventoryError("الكمية يجب أن تكون أكبر من صفر")
        return quantity

    @staticmethod
    def get_base_quantity(product_id, unit_id, quantity):
        product_unit = db.session.execute(
            select(ProductUnit).where(
                ProductUnit.product_id == product_id,
                ProductUnit.unit_id == unit_id,
            )
        ).scalar_one_or_none()

        if product_unit is None:
            raise InventoryError("الوحدة غير مربوطة بهذا المنتج")
        return quantity * product_unit.conversion_factor

    @staticmethod
    def post_movement(product_id, warehouse_id, unit_id, quantity, direction, movement_type,
                      source_type, source_id, created_by_id, idempotency_key, notes=None):
        existing = StockMovement.query.filter_by(idempotency_key=idempotency_key).first()
        if existing:
            return existing

        quantity = InventoryService.decimal_quantity(quantity)
        base_quantity = InventoryService.get_base_quantity(product_id, unit_id, quantity)

        balance = db.session.execute(
            select(StockBalance).where(
                StockBalance.product_id == product_id,
                StockBalance.warehouse_id == warehouse_id,
            ).with_for_update()
        ).scalar_one_or_none()

        if direction == "out":
            available = balance.available_quantity if balance else Decimal("0")
            if available < base_quantity:
                raise InventoryError("الكمية المتاحة غير كافية للحركة")

        if balance is None:
            balance = StockBalance(
                product_id=product_id,
                warehouse_id=warehouse_id,
                available_quantity=Decimal("0"),
            )
            db.session.add(balance)
            db.session.flush()

        if direction == "in":
            balance.available_quantity += base_quantity
        else:
            balance.available_quantity -= base_quantity

        movement = StockMovement(
            product_id=product_id,
            warehouse_id=warehouse_id,
            unit_id=unit_id,
            movement_type=movement_type,
            direction=direction,
            quantity=quantity,
            base_quantity=base_quantity,
            source_type=source_type,
            source_id=source_id,
            idempotency_key=idempotency_key,
            created_by_id=created_by_id,
            is_approved=True,
            notes=notes,
        )
        db.session.add(movement)

        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            raise InventoryError("تم تنفيذ هذه الحركة سابقًا")

        return movement

    @staticmethod
    def reverse_movement(movement, created_by_id, reason):
        if movement.reversal_of_id:
            raise InventoryError("لا يمكن عكس حركة عكسية مرة أخرى")

        reverse_direction = "out" if movement.direction == "in" else "in"
        reversal_key = f"reverse-{movement.idempotency_key}"

        reversal = InventoryService.post_movement(
            product_id=movement.product_id,
            warehouse_id=movement.warehouse_id,
            unit_id=movement.unit_id,
            quantity=movement.quantity,
            direction=reverse_direction,
            movement_type="reversal",
            source_type=movement.source_type,
            source_id=movement.source_id,
            created_by_id=created_by_id,
            idempotency_key=reversal_key,
            notes=reason,
        )
        reversal.reversal_of_id = movement.id
        db.session.flush()
        return reversal

    @staticmethod
    def create_opening_balance(reference, warehouse_id, lines, created_by_id):
        if OpeningBalance.query.filter_by(reference=reference).first():
            raise InventoryError("رقم الرصيد الافتتاحي مستخدم سابقًا")

        document = OpeningBalance(reference=reference, warehouse_id=warehouse_id, created_by_id=created_by_id)
        db.session.add(document)
        db.session.flush()

        for line in lines:
            quantity = InventoryService.decimal_quantity(line["quantity"])
            unit_id = int(line["unit_id"])
            product_id = int(line["product_id"])
            db.session.add(OpeningBalanceLine(
                opening_balance_id=document.id,
                product_id=product_id,
                unit_id=unit_id,
                quantity=quantity,
            ))
            InventoryService.post_movement(
                product_id=product_id,
                warehouse_id=warehouse_id,
                unit_id=unit_id,
                quantity=quantity,
                direction="in",
                movement_type="opening",
                source_type="opening_balance",
                source_id=document.id,
                created_by_id=created_by_id,
                idempotency_key=f"opening:{reference}:{product_id}:{unit_id}",
            )
        return document

    @staticmethod
    def create_transfer(reference, from_warehouse_id, to_warehouse_id, lines, created_by_id):
        if from_warehouse_id == to_warehouse_id:
            raise InventoryError("يجب أن يكون مخزن الإرسال مختلفًا عن مخزن الاستلام")
        if StockTransfer.query.filter_by(reference=reference).first():
            raise InventoryError("رقم التحويل مستخدم سابقًا")

        document = StockTransfer(
            reference=reference,
            from_warehouse_id=from_warehouse_id,
            to_warehouse_id=to_warehouse_id,
            created_by_id=created_by_id,
        )
        db.session.add(document)
        db.session.flush()

        for line in lines:
            quantity = InventoryService.decimal_quantity(line["quantity"])
            unit_id = int(line["unit_id"])
            product_id = int(line["product_id"])
            db.session.add(StockTransferLine(
                transfer_id=document.id,
                product_id=product_id,
                unit_id=unit_id,
                quantity=quantity,
            ))
            InventoryService.post_movement(
                product_id=product_id,
                warehouse_id=from_warehouse_id,
                unit_id=unit_id,
                quantity=quantity,
                direction="out",
                movement_type="transfer_out",
                source_type="stock_transfer",
                source_id=document.id,
                created_by_id=created_by_id,
                idempotency_key=f"transfer-out:{reference}:{product_id}:{unit_id}",
            )
            InventoryService.post_movement(
                product_id=product_id,
                warehouse_id=to_warehouse_id,
                unit_id=unit_id,
                quantity=quantity,
                direction="in",
                movement_type="transfer_in",
                source_type="stock_transfer",
                source_id=document.id,
                created_by_id=created_by_id,
                idempotency_key=f"transfer-in:{reference}:{product_id}:{unit_id}",
            )
        return document

    @staticmethod
    def create_adjustment(reference, warehouse_id, reason, lines, created_by_id):
        if StockAdjustment.query.filter_by(reference=reference).first():
            raise InventoryError("رقم التسوية مستخدم سابقًا")

        document = StockAdjustment(
            reference=reference,
            warehouse_id=warehouse_id,
            reason=reason,
            created_by_id=created_by_id,
        )
        db.session.add(document)
        db.session.flush()

        for line in lines:
            quantity = Decimal(str(line["quantity_delta"] or "0"))
            if quantity == 0:
                continue
            unit_id = int(line["unit_id"])
            product_id = int(line["product_id"])
            db.session.add(StockAdjustmentLine(
                adjustment_id=document.id,
                product_id=product_id,
                unit_id=unit_id,
                quantity_delta=quantity,
            ))
            direction = "in" if quantity > 0 else "out"
            base_quantity = abs(quantity)
            InventoryService.post_movement(
                product_id=product_id,
                warehouse_id=warehouse_id,
                unit_id=unit_id,
                quantity=base_quantity,
                direction=direction,
                movement_type="adjustment_in" if direction == "in" else "adjustment_out",
                source_type="stock_adjustment",
                source_id=document.id,
                created_by_id=created_by_id,
                idempotency_key=f"adjustment:{reference}:{product_id}:{unit_id}",
                notes=reason,
            )
        return document

    @staticmethod
    def create_stocktake(reference, warehouse_id, lines, created_by_id):
        if Stocktake.query.filter_by(reference=reference).first():
            raise InventoryError("رقم الجرد مستخدم سابقًا")

        document = Stocktake(reference=reference, warehouse_id=warehouse_id, created_by_id=created_by_id, status="posted")
        db.session.add(document)
        db.session.flush()

        for line in lines:
            product_id = int(line["product_id"])
            unit_id = int(line["unit_id"])
            try:
                counted = Decimal(str(line["counted_quantity"] or "0"))
            except (InvalidOperation, ValueError, TypeError):
                raise InventoryError("الكمية الفعلية غير صحيحة")
            if counted < 0:
                raise InventoryError("الكمية الفعلية لا يمكن أن تكون سالبة")
            balance = db.session.execute(select(StockBalance).where(
                StockBalance.product_id == product_id,
                StockBalance.warehouse_id == warehouse_id,
            )).scalar_one_or_none()
            system = balance.available_quantity if balance else Decimal("0")
            counted_base = InventoryService.get_base_quantity(product_id, unit_id, counted)
            delta = counted_base - system
            product = db.session.get(Product, product_id)
            base_unit_id = product.base_unit_id if product else unit_id

            db.session.add(StocktakeLine(
                stocktake_id=document.id,
                product_id=product_id,
                unit_id=unit_id,
                system_quantity=system,
                counted_quantity=counted_base,
            ))

            if delta > 0:
                InventoryService.post_movement(
                    product_id=product_id,
                    warehouse_id=warehouse_id,
                    unit_id=base_unit_id,
                    quantity=delta,
                    direction="in",
                    movement_type="stocktake_increase",
                    source_type="stocktake",
                    source_id=document.id,
                    created_by_id=created_by_id,
                    idempotency_key=f"stocktake:{reference}:{product_id}:{unit_id}:in",
                )
            elif delta < 0:
                InventoryService.post_movement(
                    product_id=product_id,
                    warehouse_id=warehouse_id,
                    unit_id=base_unit_id,
                    quantity=abs(delta),
                    direction="out",
                    movement_type="stocktake_decrease",
                    source_type="stocktake",
                    source_id=document.id,
                    created_by_id=created_by_id,
                    idempotency_key=f"stocktake:{reference}:{product_id}:{unit_id}:out",
                )
        return document

    @staticmethod
    def create_damaged_stock(reference, warehouse_id, product_id, unit_id, quantity, reason, created_by_id):
        if DamagedStock.query.filter_by(reference=reference).first():
            raise InventoryError("رقم مستند التلف مستخدم سابقًا")

        document = DamagedStock(
            reference=reference,
            warehouse_id=warehouse_id,
            product_id=product_id,
            unit_id=unit_id,
            quantity=InventoryService.decimal_quantity(quantity),
            reason=reason,
            created_by_id=created_by_id,
        )
        db.session.add(document)
        db.session.flush()
        InventoryService.post_movement(
            product_id=product_id,
            warehouse_id=warehouse_id,
            unit_id=unit_id,
            quantity=quantity,
            direction="out",
            movement_type="damaged",
            source_type="damaged_stock",
            source_id=document.id,
            created_by_id=created_by_id,
            idempotency_key=f"damaged:{reference}:{product_id}:{unit_id}",
            notes=reason,
        )
        return document
