"""Правила роботи з кошиком покупця (залишок по точках inventory і сума)."""

from decimal import Decimal


def get_available_stock(variant: dict) -> int:
    """Порахувати доступний залишок SKU на обраному складі чи в магазині."""
    if "available_qty" in variant:
        return max(0, int(variant["available_qty"]))
    stock = int(variant["stock_qty"])
    reserved = int(variant.get("reserved_qty", 0))
    return max(0, stock - reserved)


def validate_cart_quantity(
    variant: dict,
    new_quantity: int,
    location_label: str = "складі/магазинах",
) -> None:
    """Перевірити, що кількість >= 0 і не перевищує вільний залишок SKU."""
    # 1. Перевіряємо: кількість у кошику не може бути меншою за 0
    if new_quantity < 0:
        raise ValueError("Кількість товару не може бути меншою за 0")

    # 2. Перевіряємо доступний залишок у таблиці inventory
    available = get_available_stock(variant)
    if new_quantity > available:
        raise ValueError(
            f"На {location_label} лише {available} шт. «{variant['name']}» "
            f"({variant['size']} · {variant['color']})"
        )


def change_quantity(items, product_name, new_quantity):
    """Змінити кількість товару в списку кошика (сумісність із src/main.py)."""
    # 1. Перевіряємо на вході: кількість не може бути від'ємною
    if new_quantity < 0:
        raise ValueError("Кількість товару не може бути меншою за 0")

    # 2. Проходимо по кожному товару в кошику
    for item in items:
        if item["name"] == product_name:
            stock = item.get("stock_qty", item.get("stock"))
            if stock is not None and new_quantity > stock:
                raise ValueError(f"На складі лише {stock} шт. товару '{product_name}'")
            item["quantity"] = new_quantity
            return

    # 3. Якщо дійшли сюди — такого товару в кошику взагалі немає
    raise ValueError(f"Товар '{product_name}' не знайдено в кошику")


def calculate_subtotal(items: list[dict]) -> Decimal:
    """Порахувати точну суму всіх товарів у кошику в Decimal (без похибок float)."""
    # 1. Починаємо рахунок із точного нуля (Decimal для грошей!)
    subtotal = Decimal("0.00")

    # 2. Для кожного варіанту множимо ціну на кількість і додаємо до суми
    for item in items:
        price = Decimal(str(item["price"]))
        line_total = price * int(item["quantity"])
        subtotal = subtotal + line_total

    # 3. Повертаємо загальну суму товарів
    return subtotal.quantize(Decimal("0.01"))
