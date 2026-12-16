"""Сервіс каталогу, фасетної фільтрації, пагінації, колекцій і локацій."""

import math
from decimal import Decimal
from typing import Literal

from core.exceptions import NotFoundError
from logic.catalog import rank_search_results
from repositories import catalog_repo

SortOption = Literal["default", "price_asc", "price_desc", "newest"]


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
    size: str | None = None,
    color: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    in_stock: bool = False,
    location_id: int | None = None,
    sort: SortOption = "default",
    page: int = 1,
    limit: int = 50,
) -> dict:
    """Знайти опубліковані моделі з фасетами, сортуванням і пагінацією."""
    # 1. Завантажуємо моделі: для пошуку з sort='default' ранжуємо за релевантністю
    offset = (page - 1) * limit
    if sort == "default" and query.strip():
        raw_products = catalog_repo.search_products(
            query=query,
            category=category,
            collection=collection,
            size=size,
            color=color,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            location_id=location_id,
        )
        ranked = rank_search_results(raw_products, query=query)
        total = len(ranked)
        products = ranked[offset : offset + limit]
    else:
        products, total = catalog_repo.search_products_page(
            query=query,
            category=category,
            collection=collection,
            size=size,
            color=color,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            location_id=location_id,
            sort=sort,
            page=page,
            limit=limit,
        )

    # 2. Завантажуємо глобальні фасети вітрини (розміри, кольори, ціни, локації)
    facets = catalog_repo.get_catalog_facets()

    # 3. Рахуємо кількість сторінок і повертаємо зворотньо-сумісний контракт
    total_pages = max(1, math.ceil(total / limit))
    return {
        "products": products,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "facets": facets,
    }


def get_product_detail(slug: str) -> dict:
    """Повернути детальну картку моделі за slug із Lookbook або 404 NotFoundError."""
    # 1. Завантажуємо опубліковану модель із SKU, фото, колекціями й Lookbook
    product = catalog_repo.get_product_by_slug(slug)

    # 2. Перевіряємо наявність моделі та повертаємо картку зі списком образів
    if product is None:
        raise NotFoundError(f"Товар «{slug}» не знайдено")
    return {
        "product": product,
        "lookbooks": product.get("lookbooks", []),
        "model_looks": product.get("model_looks", []),
    }
