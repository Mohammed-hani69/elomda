from decimal import Decimal, ROUND_HALF_UP


def format_number(value):
    if not isinstance(value, Decimal):
        return value
    formatted = format(value, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def format_integer_number(value):
    if value is None:
        return value
    rounded = Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return format_number(rounded)
