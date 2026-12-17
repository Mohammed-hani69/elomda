from decimal import Decimal


def format_number(value):
    if not isinstance(value, Decimal):
        return value
    formatted = format(value, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted
