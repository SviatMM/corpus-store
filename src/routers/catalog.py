"""HTTP-маршрути каталогу одягу та взуття, категорій і омніканальних локацій."""

from fastapi import APIRouter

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
) -> dict:
    """Знайти опубліковані моделі, підтягнути SKU, залишки, фото й колекції."""
    return catalog_service.list_products(
        query=q,
        category=category,
        collection=collection,
    )


@router.get("/products/{slug}")
def get_product_route(slug: str) -> dict:
    """Повернути детальну картку моделі за унікальним slug."""
    return catalog_service.get_product_detail(slug)
