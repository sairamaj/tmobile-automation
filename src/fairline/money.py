from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
TOLERANCE = Decimal("1.00")


def money(value) -> Decimal:
    if isinstance(value, Decimal):
        amount = value
    else:
        text = str(value).strip().replace("$", "").replace(",", "")
        if text in {"", "-"}:
            return Decimal("0.00")
        amount = Decimal(text)
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def format_money(value) -> str:
    return f"{money(value):.2f}"
