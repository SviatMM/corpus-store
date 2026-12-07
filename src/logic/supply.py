"""Бізнес-правила ланцюга постачання: Китай/Бангладеш -> Склад -> 4 магазини."""

from decimal import Decimal, InvalidOperation


def calculate_purchase_order_cost(
    quantity: int,
    unit_cost_usd: Decimal | float | int,
) -> Decimal:
    """Перевірити параметри закупівлі й порахувати собівартість партії в USD."""
    # 1. Перевіряємо кількість і коректність закупівельної ціни одиниці
    if quantity <= 0:
        raise ValueError("Кількість у поставці має бути більшою за 0")
    try:
        unit_cost = Decimal(str(unit_cost_usd))
    except InvalidOperation as err:
        raise ValueError("Закупівельна ціна (USD) має бути коректним числом") from err
    if not unit_cost.is_finite() or unit_cost <= 0:
        raise ValueError("Закупівельна ціна (USD) має бути більшою за 0")

    # 2. Рахуємо точну вартість партії в Decimal
    return (unit_cost * quantity).quantize(Decimal("0.01"))


def validate_stock_transfer(
    from_location: dict,
    to_location: dict,
    available_on_source: int,
    quantity: int,
) -> None:
    """Перевірити переміщення товару зі складу в один із 4 фізичних магазинів."""
    # 1. Не можна переміщувати товар сам у себе або <= 0 шт.
    if from_location["id"] == to_location["id"]:
        raise ValueError("Локація відправлення і отримання мають бути різними")
    if quantity <= 0:
        raise ValueError("Кількість для переміщення має бути більшою за 0")

    # 2. Перевіряємо, що на складі достатньо вільного залишку (без зарезервованого)
    if quantity > available_on_source:
        raise ValueError(
            f"На «{from_location['name']}» вільно лише {available_on_source} шт."
        )
