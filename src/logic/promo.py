"""Правила застосування промокодів (відсоток або фіксована знижка)."""

from datetime import UTC, datetime
from decimal import Decimal


def calculate_discount(subtotal: Decimal, promo: dict | None) -> Decimal:
    """Перевірити умови промокоду й порахувати точну суму знижки в Decimal."""
    # 1. Якщо промокод не введений або кошик порожній — знижка 0 грн
    if promo is None or subtotal <= 0:
        return Decimal("0.00")

    # 2. Перевіряємо термін дії промокоду
    now_utc = datetime.now(UTC)
    if promo["valid_until"] < now_utc:
        raise ValueError(f"Термін дії промокоду «{promo['code']}» вже минув")

    # 3. Перевіряємо мінімальну суму замовлення
    min_total = Decimal(str(promo["min_order_total"]))
    if subtotal < min_total:
        raise ValueError(f"Промокод «{promo['code']}» діє від {int(min_total)} грн")

    # 4. Рахуємо знижку: відсоткову або фіксовану (але не більше за суму кошика)
    value = Decimal(str(promo["discount_value"]))
    if promo["discount_type"] == "percent":
        discount = (subtotal * value / Decimal("100")).quantize(Decimal("0.01"))
    else:
        discount = value.quantize(Decimal("0.01"))

    return min(discount, subtotal)
