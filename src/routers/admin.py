"""HTTP-маршрути бек-офісу менеджера й адміністратора (POS, статуси, ролі)."""

from fastapi import APIRouter

from routers.deps import AdminUser, StaffUser
from schemas.admin import (
    AdminUserUpdateRequest,
    OrderStatusUpdateRequest,
    PosOrderRequest,
)
from services import admin_service

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/orders")
def list_admin_orders_route(
    user: StaffUser,
    status: str | None = None,
    location_id: int | None = None,
    channel: str | None = None,
) -> dict:
    """Повернути замовлення бек-офісу (менеджер бачить лише свій простір)."""
    return admin_service.list_admin_orders(
        user,
        status=status,
        location_id=location_id,
        channel=channel,
    )


@router.post("/orders", status_code=201)
def create_pos_order_route(body: PosOrderRequest, user: StaffUser) -> dict:
    """Оформити POS- або телефонне замовлення від імені клієнта."""
    return admin_service.create_pos_order(user, body)


@router.patch("/orders/{order_id}/status")
def update_order_status_route(
    order_id: int,
    body: OrderStatusUpdateRequest,
    user: StaffUser,
) -> dict:
    """Змінити статус замовлення (packing, shipped, delivered, cancelled)."""
    return admin_service.update_order_status(user, order_id, body)


@router.get("/customers")
def search_customers_route(_user: StaffUser, q: str = "") -> dict:
    """Знайти покупців за email, ПІБ або телефоном для POS-оформлення."""
    return admin_service.search_customers(query=q)


@router.get("/users")
def list_users_route(_user: AdminUser) -> dict:
    """Повернути перелік усіх користувачів, менеджерів просторів і адміністраторів."""
    return admin_service.list_users()


@router.patch("/users/{user_id}")
def update_user_route(
    user_id: int,
    body: AdminUserUpdateRequest,
    user: AdminUser,
) -> dict:
    """Оновити роль, простір, VIP-статус або активність користувача."""
    return admin_service.update_user(user, user_id, body)
