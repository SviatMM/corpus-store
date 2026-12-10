"""HTTP-маршрути кошика покупця з перевіркою залишків, промокодів і доставки."""

from typing import Annotated

from fastapi import APIRouter, Header

from routers.deps import CurrentUser
from schemas.cart import CartItemRequest
from schemas.promo import PromoValidateRequest
from schemas.responses import CartSnapshotResponse, PromoValidateResponse
from services import cart_service, promo_service

router = APIRouter(prefix="/api/v1/cart", tags=["cart"])


@router.post(
    "/validate-promo",
    response_model=PromoValidateResponse,
    response_model_exclude_unset=True,
)
def validate_promo_route(
    body: PromoValidateRequest,
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    """Публічно перевірити промокод у PostgreSQL для гостя або авторизованого юзера."""
    return promo_service.validate_promo_for_header(
        body,
        authorization=authorization,
    )


@router.get("", response_model=CartSnapshotResponse)
def get_cart_route(
    user: CurrentUser,
    promo_code: str = "",
    fulfillment_type: str = "delivery",
    pickup_location_id: int | None = None,
) -> dict:
    """Завантажити кошик із залишками обраної локації, промокодом і доставкою."""
    return cart_service.get_cart_snapshot(
        user["id"],
        promo_code=promo_code,
        fulfillment_type=fulfillment_type,
        pickup_location_id=pickup_location_id,
    )


@router.post("/items", response_model=CartSnapshotResponse)
def update_cart_item_route(body: CartItemRequest, user: CurrentUser) -> dict:
    """Додати або оновити SKU-варіант у кошику (mode: set або add)."""
    return cart_service.update_cart_item(
        user["id"],
        body.variant_id,
        body.quantity,
        location_id=body.location_id,
        mode=body.mode,
    )


@router.delete("/items/{variant_id}", response_model=CartSnapshotResponse)
def delete_cart_item_route(variant_id: int, user: CurrentUser) -> dict:
    """Видалити конкретний SKU-варіант із кошика користувача."""
    return cart_service.delete_cart_item(user["id"], variant_id)
