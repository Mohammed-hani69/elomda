from decimal import Decimal

from flask import has_request_context, request

from app.extensions import db
from app.modules.settings.models import AuditLog, SystemSetting


DEFAULT_SETTINGS = {
    "company_name": ("ELOMDA", "text"),
    "company_address": ("", "text"),
    "company_phone": ("", "text"),
    "company_tax_number": ("", "text"),
    "company_logo": ("", "text"),
    "invoice_prefix": ("INV", "text"),
    "invoice_next_number": ("1", "integer"),
    "quotation_prefix": ("QT", "text"),
    "purchase_prefix": ("PO", "text"),
    "sales_return_prefix": ("SR", "text"),
    "purchase_return_prefix": ("PR", "text"),
    "barcode_prefix": ("", "text"),
    "barcode_digits": ("13", "integer"),
    "tax_rate": ("0", "decimal"),
    "tax_inclusive": ("false", "boolean"),
    "currency_code": ("EGP", "text"),
    "currency_symbol": ("ج.م", "text"),
    "stock_alert_threshold": ("0", "decimal"),
}


class SettingsService:
    @staticmethod
    def ensure_defaults():
        for key, (value, value_type) in DEFAULT_SETTINGS.items():
            if SystemSetting.query.filter_by(key=key).first() is None:
                db.session.add(SystemSetting(key=key, value=value, value_type=value_type))
        db.session.commit()

    @staticmethod
    def get(key, default=""):
        setting = SystemSetting.query.filter_by(key=key).first()
        return setting.value if setting is not None else default

    @staticmethod
    def get_decimal(key, default="0"):
        try:
            return Decimal(SettingsService.get(key, default))
        except Exception:
            return Decimal(default)

    @staticmethod
    def update(values, user_id):
        for key, setting_type in ((key, value_type) for key, (_, value_type) in DEFAULT_SETTINGS.items()):
            if key not in values:
                continue
            setting = SystemSetting.query.filter_by(key=key).first()
            value = values[key].strip()
            if setting is None:
                setting = SystemSetting(key=key, value_type=setting_type)
                db.session.add(setting)
            setting.value = value
            setting.updated_by_id = user_id
        db.session.commit()

    @staticmethod
    def log(action, entity_type, entity_id=None, details=None, user_id=None):
        db.session.add(AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            details=details,
            ip_address=request.remote_addr if has_request_context() else None,
        ))
