"""Сервіс обраних моделей (wishlist) авторизованого покупця."""

from repositories import wishlist_repo


def get_wishlist(user_id: int) -> dict:
    """Повернути повні картки обраних моделей та список їхніх ID для покупця."""
    # 1. Завантажуємо опубліковані обрані моделі покупця з варіантами й залишками
    items = wishlist_repo.list_wishlist_products(user_id)

    # 2. Формуємо узгоджений список ID та повертаємо клієнту
    product_ids = [int(item["id"]) for item in items]
    return {
        "items": items,
        "product_ids": product_ids,
    }


def add_to_wishlist(user_id: int, product_id: int) -> dict:
    """Додати опубліковану модель у wishlist покупця й повернути актуальні ID."""
    # 1. Зберігаємо товар у wishlist із перевіркою статусу published у БД
    product_ids = wishlist_repo.add_wishlist_item(user_id, product_id)

    # 2. Повертаємо підтвердження збереження та оновлений масив ID
    return {
        "saved": True,
        "product_id": product_id,
        "product_ids": product_ids,
    }


def remove_from_wishlist(user_id: int, product_id: int) -> dict:
    """Видалити модель із wishlist покупця й повернути оновлений масив ID."""
    # 1. Видаляємо запис лише для поточного користувача в PostgreSQL
    product_ids = wishlist_repo.remove_wishlist_item(user_id, product_id)

    # 2. Повертаємо підтвердження видалення та оновлений масив ID
    return {
        "saved": False,
        "product_id": product_id,
        "product_ids": product_ids,
    }
