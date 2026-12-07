"""HTTP-маршрути каталогу, фасетів, пагінації, Lookbook і омніканальних локацій."""

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from services import catalog_service

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get("/locations")
def list_locations_route() -> dict:
    """Повернути Центральний склад і 4 фізичні магазини (Київ/Львів/Одеса/Харків)."""
    return catalog_service.get_locations()


@router.get("/categories")
def list_categories_route() -> dict:
    """Повернути дерево категорій і підкатегорій із таблиці categories."""
    return catalog_service.get_categories()


@router.get("/collections")
def list_collections_route() -> dict:
    """Повернути опубліковані колекції з кількістю та slug-переліком моделей."""
    return catalog_service.get_collections()


@router.get("/lookbooks")
def list_lookbooks_route() -> dict:
    """Повернути активні образи Lookbook опублікованих колекцій із БД."""
    return catalog_service.get_lookbooks()


@router.get("/products")
def list_products_route(
    q: str = "",
    category: str = "Усі",
    collection: str | None = None,
    size: Annotated[str | None, Query(max_length=32)] = None,
    color: Annotated[str | None, Query(max_length=64)] = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    in_stock: Annotated[bool, Query()] = False,
    location_id: Annotated[int | None, Query(gt=0)] = None,
    sort: Annotated[
        Literal["default", "price_asc", "price_desc", "newest"],
        Query(),
    ] = "default",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    """Знайти опубліковані моделі з фасетами, сортуванням і пагінацією."""
    return catalog_service.list_products(
        query=q,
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


@router.get("/products/{slug}")
def get_product_route(slug: str) -> dict:
    """Повернути детальну картку моделі за унікальним slug із образами Lookbook."""
    return catalog_service.get_product_detail(slug)
