"""HTTP-маршрути живого пошуку міст, відділень і вулиць перевізників України."""

from fastapi import APIRouter

from services import shipping_service

router = APIRouter(prefix="/api/v1/shipping", tags=["shipping"])


@router.get("/cities")
def search_cities_route(q: str = "") -> dict:
    """Знайти населені пункти України через живий API Нової Пошти."""
    return shipping_service.search_cities(q)


@router.get("/warehouses")
def search_warehouses_route(
    city: str = "",
    city_ref: str = "",
    carrier: str = "NovaPoshta",
    q: str = "",
) -> dict:
    """Повернути живий перелік відділень або поштоматів у вибраному місті."""
    return shipping_service.search_warehouses(
        city=city,
        city_ref=city_ref,
        carrier=carrier,
        query=q,
    )


@router.get("/streets")
def search_streets_route(
    settlement_ref: str = "",
    city: str = "",
    q: str = "",
) -> dict:
    """Повернути живий перелік вулиць для кур'єрської доставки Новою Поштою."""
    return shipping_service.search_streets(
        settlement_ref=settlement_ref,
        city=city,
        query=q,
    )
