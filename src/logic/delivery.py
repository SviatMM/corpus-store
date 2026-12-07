"""Правила розрахунку доставки зі складу або безкоштовного самовивозу."""

from decimal import Decimal

FREE_DELIVERY_THRESHOLD = Decimal("4000.00")
STANDARD_DELIVERY_COST = Decimal("120.00")


def calculate_delivery_cost(
    subtotal: Decimal | int | float,
    fulfillment_type: str = "delivery",
) -> Decimal:
    """Самовивіз із магазину завжди 0 грн; доставка зі складу від 4000 — 0 грн."""
    amount = Decimal(str(subtotal))

    # 1. За порожній кошик гроші за доставку не беремо
    if amount <= 0:
        return Decimal("0.00")

    # 2. Самовивіз із фізичного простору (Київ/Львів/Одеса/Харків) — завжди 0 грн
    if fulfillment_type == "pickup":
        return Decimal("0.00")

    # 3. Доставка зі складу Новою Поштою / Укрпоштою від 4000 грн безкоштовна
    if amount >= FREE_DELIVERY_THRESHOLD:
        return Decimal("0.00")

    # 4. Стандартна вартість доставки зі складу
    return STANDARD_DELIVERY_COST


def check_delivery(amount: Decimal | int | float) -> str:
    """Повернути назву доставки для звіту магазину."""
    if calculate_delivery_cost(amount) == 0:
        return "Безкоштовна"

    return "Платна"
