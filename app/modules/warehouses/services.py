from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.branches.models import Warehouse


class WarehouseService:
    @staticmethod
    def create_warehouse(name, branch_id, location, is_active=True):
        name = " ".join(name.strip().split())
        if not name or not branch_id:
            raise ValueError("اسم المخزن وفرعه مطلوبان")

        warehouse = Warehouse(
            code=f"TMP-{uuid4().hex}",
            name=name,
            branch_id=branch_id,
            location=location.strip() or None,
            is_active=is_active,
        )
        db.session.add(warehouse)
        try:
            db.session.flush()
            sequence = warehouse.id
            while True:
                code = f"WH-{sequence:05d}"
                if not Warehouse.query.filter_by(code=code).first():
                    warehouse.code = code
                    break
                sequence += 1
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("تعذر إنشاء رمز تلقائي فريد للمخزن، حاول مرة أخرى")
        return warehouse

    @staticmethod
    def update_warehouse(warehouse, name, branch_id, location, is_active):
        name = " ".join(name.strip().split())
        if not name or not branch_id:
            raise ValueError("اسم المخزن وفرعه مطلوبان")

        warehouse.name = name
        warehouse.branch_id = branch_id
        warehouse.location = location.strip() or None
        warehouse.is_active = is_active
        db.session.commit()
        return warehouse
