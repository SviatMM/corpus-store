"""Сервіс кошика покупця: розрахунок суми, режими set/add, промокоди й доставка."""

from decimal import Decimal

from core.exceptions import NotFoundError, StoreError
from db.connection import money_float
from logic.cart import calculate_subtotal, validate_cart_quantity
from logic.fulfillment import get_fulfillment_strategy
from logic.promo import calculate_discount
from repositories import cart_repo, catalog_repo, order_repo, promo_repo

MAX_ITEM_QUANTITY = 50


def get_cart_snapshot(
    user_id: int,
    promo_code: str = "",
    fulfillment_type: str = "delivery",
    pickup_location_id: int | None = None,
) -> dict:
    """Порахувати кошик із залишком локації, промокодом і стратегією доставки."""
    # 1. Звільняємо прострочені резерви перед розрахунком доступних залишків
    order_repo.release_expired_reservations()

    # 2. Обираємо стратегію виконання і завантажуємо позиції кошика з БД
    strategy = get_fulfillment_strategy(fulfillment_type)
    items = cart_repo.load_user_cart(
        user_id,
        fulfillment_type=strategy.mode,
        pickup_location_id=pickup_location_id,
    )
    subtotal = calculate_subtotal(items)

    # 3. Перевіряємо промокод (за наявності) із лімітами й рахуємо знижку в Decimal
    promo_row = None
    promo_error = None
    discount = Decimal("0.00")
    if promo_code and promo_code.strip():
        promo_row = promo_repo.get_promo_by_code(promo_code)
        if promo_row is None:
            promo_error = f"Промокод «{promo_code.strip()}» не знайдено"
        else:
            user_used_count = promo_repo.count_user_promo_uses(user_id, promo_row["id"])
            try:
                discount = calculate_discount(
                    subtotal,
                    promo_row,
                    user_used_count=user_used_count,
                )
            except ValueError as err:
                promo_error = str(err)

    # 4. Рахуємо доставку через Strategy і повертаємо повний знімок кошика
    delivery_cost = strategy.calculate_cost(subtotal - discount)
    total = (subtotal - discount + delivery_cost).quantize(Decimal("0.01"))
    return {
        "items": items,
        "subtotal": money_float(subtotal),
        "discount_amount": money_float(discount),
        "delivery_cost": money_float(delivery_cost),
        "total": money_float(total),
        "fulfillment_type": strategy.mode,
        "pickup_location_id": pickup_location_id,
        "promo_code": promo_row["code"] if (promo_row and not promo_error) else None,
        "promo_error": promo_error,
    }


def update_cart_item(
    user_id: int,
    variant_id: int,
    quantity: int,
    location_id: int | None = None,
    mode: str = "set",
) -> dict:
    """Перевірити залишок SKU, оновити позицію (set або add) і повернути кошик."""
    # 1. Звільняємо прострочені резерви і завантажуємо активний SKU із залишком
    order_repo.release_expired_reservations()
    variant = catalog_repo.get_variant_stock_summary(
        variant_id, location_id=location_id
    )
    if variant is None:
        raise NotFoundError("Варіант товару не знайдено")

    # 2. Визначаємо цільову кількість для режиму set або add
    if mode == "add":
        current_qty = cart_repo.get_cart_item_quantity(user_id, variant_id)
        target_qty = current_qty + quantity
        if target_qty > MAX_ITEM_QUANTITY:
            raise StoreError(
                f"Максимум {MAX_ITEM_QUANTITY} одиниць одного SKU в кошику"
            )
    else:
        target_qty = quantity

    # 3. Перевіряємо кількість на невід'ємність і доступність у inventory
    try:
        validate_cart_quantity(
            variant, target_qty, location_label=variant["location_name"]
        )
    except ValueError as err:
        raise StoreError(str(err)) from err

    # 4. Зберігаємо нову кількість у cart_items і повертаємо оновлений кошик
    cart_repo.upsert_cart_item(user_id, variant_id, target_qty)
    return get_cart_snapshot(user_id)


def delete_cart_item(user_id: int, variant_id: int) -> dict:
    """Видалити SKU-варіант із кошика користувача і повернути оновлений знімок."""
    # 1. Видаляємо позицію з таблиці cart_items
    cart_repo.remove_cart_item(user_id, variant_id)

    # 2. Повертаємо перерахований стан кошика
    return get_cart_snapshot(user_id)
