from decimal import Decimal, InvalidOperation


DOCUMENT_STATES = {
    "draft": "مسودة",
    "approved": "معتمدة",
    "paid": "مدفوعة",
    "cancelled": "ملغاة",
    "reversed": "معكوسة",
    "converted": "محولة",
}


class DocumentRules:
    @staticmethod
    def can_edit(status):
        return status == "draft"

    @staticmethod
    def can_approve(status):
        return status == "draft"

    @staticmethod
    def can_cancel(status):
        return status in {"draft", "approved", "paid"}

    @staticmethod
    def can_reverse(status):
        return status in {"approved", "paid"}

    @staticmethod
    def can_convert(status):
        return status == "draft"

    @staticmethod
    def parse_decimal(value, default="0"):
        try:
            return Decimal(str(value or default))
        except (InvalidOperation, ValueError, TypeError):
            return None

    @staticmethod
    def validate_whole_number(value, field_name, default="0"):
        amount = DocumentRules.parse_decimal(value, default)
        if amount is None:
            raise ValueError(f"{field_name} يجب أن يكون رقمًا صحيحًا")
        if amount != amount.to_integral_value():
            raise ValueError(f"{field_name} يجب أن يكون رقمًا صحيحًا بدون كسور")
        return amount

    @staticmethod
    def validate_non_negative(value, field_name, default="0"):
        amount = DocumentRules.parse_decimal(value, default)
        if amount is None:
            raise ValueError(f"{field_name} غير صحيح")
        if amount < 0:
            raise ValueError(f"{field_name} لا يمكن أن يكون سالبًا")
        return amount

    @staticmethod
    def validate_positive(value, field_name, default="0"):
        amount = DocumentRules.parse_decimal(value, default)
        if amount is None:
            raise ValueError(f"{field_name} غير صحيح")
        if amount <= 0:
            raise ValueError(f"{field_name} يجب أن يكون أكبر من صفر")
        return amount
