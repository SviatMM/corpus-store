"""Сервіс каталогу колекції, категорій та омніканальних локацій."""

from core.exceptions import NotFoundError
from logic.catalog import rank_search_results
from repositories import catalog_repo


def get_locations() -> dict:
    """Повернути Центральний склад і 4 фізичні простори CORPUS TERRAE."""
    return {"locations": catalog_repo.list_locations()}


def get_categories() -> dict:
    """Повернути дерево категорій колекції CORPUS TERRAE."""
    return {"categories": catalog_repo.list_categories()}


def get_collections() -> dict:
    """Повернути опубліковані колекції з кількістю та slug-ами живих моделей."""
    return {"collections": catalog_repo.list_published_collections()}


def get_lookbooks() -> dict:
    """Повернути активні образи Lookbook опублікованих колекцій із БД."""
    return {"lookbooks": catalog_repo.list_published_lookbooks()}


def list_products(
    query: str = "",
    category: str = "Усі",
    collection: str | None = None,
) -> dict:
    """Знайти опубліковані моделі за фільтрами, підтягнути SKU та відранжувати."""
    # 1. Завантажуємо опубліковані моделі з варіантами, залишками, фото й колекціями
    raw_products = catalog_repo.search_products(
        query=query,
        category=category,
        collection=collection,
    )

    # 2. Рахуємо релевантність пошуку і повертаємо відсортовані картки
    ranked = rank_search_results(raw_products, query=query)
    return {"products": ranked}


def get_product_detail(slug: str) -> dict:
    """Повернути детальну картку моделі за slug або підняти 404 NotFoundError."""
    # 1. Завантажуємо модель за унікальним slug із PostgreSQL
    product = catalog_repo.get_product_by_slug(slug)

    # 2. Перевіряємо наявність моделі та повертаємо її клієнту
    if product is None:
        raise NotFoundError(f"Товар «{slug}» не знайдено")
    return {"product": product}
