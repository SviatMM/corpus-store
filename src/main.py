"""CLI-перевірка чистих бізнес-правил кошика й доставки CORPUS TERRAE."""

from decimal import Decimal

from data.cart import cart_items
from logic.cart import calculate_subtotal, change_quantity
from logic.delivery import calculate_delivery_cost


def main():
    """Оновити кошик і вивести підсумковий чек покупця в консоль."""
    # 1. Покупець змінює кількість балаклав на 3 штуки
    change_quantity(cart_items, "Балаклава-штурмовка Stratum", 3)

    # 2. Виводимо кожну позицію кошика
    print("Кошик CORPUS TERRAE:")
    for item in cart_items:
        name = str(item["name"])
        price = Decimal(str(item["price"]))
        quantity = int(str(item["quantity"]))
        line_total = price * quantity
        print(f"  {name}: {price} грн × {quantity} = {line_total} грн")

    # 3. Рахуємо суму товарів, доставку і фінальну суму до оплати
    subtotal = calculate_subtotal(cart_items)
    delivery_cost = calculate_delivery_cost(subtotal)
    total = subtotal + delivery_cost

    # 4. Виводимо підсумок чеку
    print(f"Товари: {subtotal} грн")
    print(f"Доставка: {delivery_cost} грн")
    print(f"До оплати: {total} грн")


if __name__ == "__main__":
    main()
