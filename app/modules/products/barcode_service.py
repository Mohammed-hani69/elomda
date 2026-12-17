from uuid import uuid4

from app.extensions import db
from app.modules.products.models import Product, ProductBarcode


def generate_ean13():
    prefix = "200" + "".join(str(int(char, 16)) for char in uuid4().hex[:8])
    base = (prefix[:12]).zfill(12)
    total = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(base))
    check_digit = (10 - (total % 10)) % 10
    barcode = base + str(check_digit)

    if ProductBarcode.query.filter_by(barcode=barcode).first():
        return generate_ean13()
    return barcode


def ensure_product_barcode(product: Product, unit_id: int):
    barcode = ProductBarcode.query.filter_by(
        product_id=product.id,
        unit_id=unit_id,
    ).first()
    if barcode is not None:
        changed = not barcode.is_active
        barcode.is_active = True
        return barcode, changed

    is_primary = ProductBarcode.query.filter_by(
        product_id=product.id,
        is_primary=True,
    ).first() is None
    barcode = ProductBarcode(
        product_id=product.id,
        unit_id=unit_id,
        barcode=generate_ean13(),
        is_primary=is_primary,
        is_active=True,
    )
    db.session.add(barcode)
    return barcode, True


def bars_for_text(value):
    left_patterns = {
        "0": "0001101", "1": "0011001", "2": "0010011", "3": "0111101",
        "4": "0100011", "5": "0110001", "6": "0101111", "7": "0111011",
        "8": "0110111", "9": "0001011",
    }
    left_g_patterns = {
        "0": "0100111", "1": "0110011", "2": "0011011", "3": "0100001",
        "4": "0011101", "5": "0111001", "6": "0000101", "7": "0010001",
        "8": "0001001", "9": "0010111",
    }
    right_patterns = {
        "0": "1110010", "1": "1100110", "2": "1101100", "3": "1000010",
        "4": "1011100", "5": "1001110", "6": "1010000", "7": "1000100",
        "8": "1001000", "9": "1110100",
    }
    first_digit_parity = {
        "0": "LLLLLL", "1": "LLGLGG", "2": "LLGGLG", "3": "LLGGGL",
        "4": "LGLLGG", "5": "LGGLLG", "6": "LGGGLL", "7": "LGLGLG",
        "8": "LGLGGL", "9": "LGGLGL",
    }

    digits = str(value)
    if len(digits) != 13 or not digits.isdigit():
        raise ValueError("EAN-13 barcode must contain exactly 13 digits")

    parity = first_digit_parity[digits[0]]
    left = "".join(
        (left_patterns if encoding == "L" else left_g_patterns)[digit]
        for encoding, digit in zip(parity, digits[1:7])
    )
    right = "".join(right_patterns[digit] for digit in digits[7:])
    return "101" + left + "01010" + right + "101"
