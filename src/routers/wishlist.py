"""HTTP-маршрути обраних моделей (wishlist) авторизованого користувача."""

from typing import Annotated

from fastapi import APIRouter, Path

from routers.deps import CurrentUser
from schemas.responses import WishlistResponse, WishlistToggleResponse
from services import wishlist_service

router = APIRouter(prefix="/api/v1/wishlist", tags=["wishlist"])


@router.get("", response_model=WishlistResponse)
def get_wishlist_route(user: CurrentUser) -> dict:
    """Повернути обрані моделі й перелік їхніх ID поточного користувача."""
    return wishlist_service.get_wishlist(user["id"])


@router.post("/{product_id}", response_model=WishlistToggleResponse)
def add_wishlist_item_route(
    product_id: Annotated[int, Path(gt=0)],
    user: CurrentUser,
) -> dict:
    """Додати опубліковану модель у wishlist поточного користувача."""
    return wishlist_service.add_to_wishlist(user["id"], product_id)


@router.delete("/{product_id}", response_model=WishlistToggleResponse)
def remove_wishlist_item_route(
    product_id: Annotated[int, Path(gt=0)],
    user: CurrentUser,
) -> dict:
    """Видалити модель із wishlist поточного користувача."""
    return wishlist_service.remove_from_wishlist(user["id"], product_id)
