"""Правила застосування промокодів (відсоток, фіксована знижка, ліміти й активність)."""

from datetime import UTC, datetime
from decimal import Decimal


def validate_promo_eligibility(
    promo: dict,
    now: datetime | None = None,
    *,
    user_used_count: int = 0,
) -> None:
    """Перевірити активність, термін дії та ліміти використань промокоду."""
    # 1. Перевіряємо, чи промокод активний
    if promo.get("is_active", True) is False:
        raise ValueError("Промокод деактивовано.")

    # 2. Перевіряємо термін дії промокоду в UTC
    now_utc = now if now is not None else datetime.now(UTC)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    valid_until = promo["valid_until"]
    if valid_until.tzinfo is None:
        valid_until = valid_until.replace(tzinfo=UTC)
    if valid_until < now_utc:
        raise ValueError(f"Термін дії промокоду «{promo['code']}» вже минув")

    # 3. Перевіряємо глобальний ліміт застосувань промокоду (max_uses)
    if promo.get("max_uses") is not None and int(promo.get("used_count", 0)) >= int(
        promo["max_uses"]
    ):
        raise ValueError("Ліміт використань промокоду вичерпано.")

    # 4. Перевіряємо персональний ліміт застосувань на користувача (per_user_limit)
    if promo.get("per_user_limit") is not None and user_used_count >= int(
        promo["per_user_limit"]
    ):
        raise ValueError(
            "Ви вже використали максимальну кількість застосувань цього промокоду."
        )


def calculate_discount(
    subtotal: Decimal,
    promo: dict | None,
    now: datetime | None = None,
    *,
    user_used_count: int = 0,
) -> Decimal:
    """Перевірити умови промокоду й порахувати точну суму знижки в Decimal."""
    # 1. Якщо промокод не введений або кошик порожній — знижка 0 грн
    if promo is None or subtotal <= 0:
        return Decimal("0.00")

    # 2. Перевіряємо активність, термін дії та ліміти використань промокоду
    validate_promo_eligibility(promo, now=now, user_used_count=user_used_count)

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
