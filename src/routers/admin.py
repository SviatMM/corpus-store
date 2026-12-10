"""HTTP-маршрути бек-офісу менеджера й адміністратора (POS, статуси, ролі, промо)."""

from fastapi import APIRouter

from routers.deps import AdminUser, StaffUser
from schemas.admin import (
    AdminUserUpdateRequest,
    OrderStatusUpdateRequest,
    PosOrderRequest,
)
from schemas.promo import PromoCreateRequest, PromoUpdateRequest
from services import admin_service, promo_service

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
def search_customers_route(user: StaffUser, q: str = "") -> dict:
    """Знайти покупців за email, ПІБ або телефоном для POS-оформлення."""
    return admin_service.search_customers(user, query=q)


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


@router.get("/promos")
def list_promos_route(_user: AdminUser) -> dict:
    """Повернути всі промокоди з лімітами й лічильниками використань (адмін)."""
    return promo_service.list_promos()


@router.post("/promos", status_code=201)
def create_promo_route(body: PromoCreateRequest, _user: AdminUser) -> dict:
    """Створити новий промокод із лімітами та терміном дії (адмін)."""
    return promo_service.create_promo(body)


@router.patch("/promos/{promo_id}")
def update_promo_route(
    promo_id: int,
    body: PromoUpdateRequest,
    _user: AdminUser,
) -> dict:
    """Оновити активність, поріг, термін або ліміти промокоду (адмін)."""
    return promo_service.update_promo(promo_id, body)


@router.get("/reconciliation")
def get_bank_reconciliation_route(_user: AdminUser) -> dict:
    """Звірити платежі CORPUS BANK із bank_db та показати ретраї рефандів."""
    return admin_service.get_bank_reconciliation()


@router.post("/reconciliation/{event_id}/retry-refund")
def retry_refund_outbox_route(event_id: str, _user: AdminUser) -> dict:
    """Повторно виконати банківський рефанд за подією Transactional Outbox."""
    return admin_service.retry_refund_outbox_event(event_id)


@router.get("/analytics")
def get_sales_analytics_route(
    user: StaffUser,
    location_id: int | None = None,
) -> dict:
    """Повернути KPI продажів, канали, локації, топ-товари й low-stock alerts."""
    return admin_service.get_sales_analytics(user, location_id=location_id)
