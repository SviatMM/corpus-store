"""HTTP-маршрути бек-офісу менеджера й адміністратора (POS, статуси, ролі, промо)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Path, Query

from routers.deps import AdminUser, StaffUser
from schemas.admin import (
    AdminUserUpdateRequest,
    OrderStatusUpdateRequest,
    PosOrderRequest,
)
from schemas.promo import PromoCreateRequest, PromoUpdateRequest
from schemas.responses import (
    AdminCustomersResponse,
    AdminOrderListResponse,
    AdminOrderStatusResponse,
    AdminPosOrderResponse,
    AdminUsersResponse,
    AdminUserUpdateResponse,
    AuditLogsResponse,
    BankReconciliationResponse,
    OrderStatusHistoryResponse,
    PromoListResponse,
    PromoMutationResponse,
    RetryRefundResponse,
    SalesAnalyticsResponse,
)
from services import admin_service, outbox_relay, promo_service

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get(
    "/orders",
    response_model=AdminOrderListResponse,
    response_model_exclude_unset=True,
)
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


@router.post(
    "/orders",
    status_code=201,
    response_model=AdminPosOrderResponse,
    response_model_exclude_unset=True,
)
def create_pos_order_route(body: PosOrderRequest, user: StaffUser) -> dict:
    """Оформити POS- або телефонне замовлення від імені клієнта."""
    return admin_service.create_pos_order(user, body)


@router.patch(
    "/orders/{order_id}/status",
    response_model=AdminOrderStatusResponse,
    response_model_exclude_unset=True,
)
def update_order_status_route(
    order_id: int,
    body: OrderStatusUpdateRequest,
    user: StaffUser,
    background_tasks: BackgroundTasks,
) -> dict:
    """Змінити статус замовлення (packing, shipped, delivered, cancelled)."""
    # 1. Оновлюємо статус замовлення та пишемо подію у Transactional Outbox
    result = admin_service.update_order_status(user, order_id, body)

    # 2. У serverless-режимі запускаємо неблокуючий inline-дренаж подій у CRM
    if outbox_relay.should_inline_flush():
        background_tasks.add_task(outbox_relay.flush_crm_outbox_best_effort)
    return result


@router.get(
    "/orders/{order_id}/history",
    response_model=OrderStatusHistoryResponse,
)
def get_order_status_history_route(
    order_id: Annotated[int, Path(gt=0)],
    user: StaffUser,
) -> dict:
    """Повернути хронологічну історію статусів замовлення (із RBAC-простором)."""
    return admin_service.get_order_status_history(user, order_id)


@router.get("/audit-logs", response_model=AuditLogsResponse)
def list_audit_logs_route(
    _user: AdminUser,
    entity_type: Annotated[str | None, Query(max_length=80)] = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """Повернути пагінований журнал дій персоналу audit_logs (лише адмін)."""
    return admin_service.list_audit_logs(
        entity_type=entity_type,
        action=action,
        limit=limit,
        offset=offset,
    )


@router.get("/customers", response_model=AdminCustomersResponse)
def search_customers_route(user: StaffUser, q: str = "") -> dict:
    """Знайти покупців за email, ПІБ або телефоном для POS-оформлення."""
    return admin_service.search_customers(user, query=q)


@router.get("/users", response_model=AdminUsersResponse)
def list_users_route(_user: AdminUser) -> dict:
    """Повернути перелік усіх користувачів, менеджерів просторів і адміністраторів."""
    return admin_service.list_users()


@router.patch("/users/{user_id}", response_model=AdminUserUpdateResponse)
def update_user_route(
    user_id: int,
    body: AdminUserUpdateRequest,
    user: AdminUser,
) -> dict:
    """Оновити роль, простір, VIP-статус або активність користувача."""
    return admin_service.update_user(user, user_id, body)


@router.get("/promos", response_model=PromoListResponse)
def list_promos_route(_user: AdminUser) -> dict:
    """Повернути всі промокоди з лімітами й лічильниками використань (адмін)."""
    return promo_service.list_promos()


@router.post("/promos", status_code=201, response_model=PromoMutationResponse)
def create_promo_route(body: PromoCreateRequest, user: AdminUser) -> dict:
    """Створити новий промокод із лімітами та терміном дії (адмін)."""
    return promo_service.create_promo(body, actor=user)


@router.patch("/promos/{promo_id}", response_model=PromoMutationResponse)
def update_promo_route(
    promo_id: int,
    body: PromoUpdateRequest,
    user: AdminUser,
) -> dict:
    """Оновити активність, поріг, термін або ліміти промокоду (адмін)."""
    return promo_service.update_promo(promo_id, body, actor=user)


@router.get(
    "/reconciliation",
    response_model=BankReconciliationResponse,
    response_model_exclude_unset=True,
)
def get_bank_reconciliation_route(_user: AdminUser) -> dict:
    """Звірити платежі CORPUS BANK із bank_db та показати ретраї рефандів."""
    return admin_service.get_bank_reconciliation()


@router.post(
    "/reconciliation/{event_id}/retry-refund",
    response_model=RetryRefundResponse,
)
def retry_refund_outbox_route(event_id: str, _user: AdminUser) -> dict:
    """Повторно виконати банківський рефанд за подією Transactional Outbox."""
    return admin_service.retry_refund_outbox_event(event_id)


@router.get("/analytics", response_model=SalesAnalyticsResponse)
def get_sales_analytics_route(
    user: StaffUser,
    location_id: int | None = None,
) -> dict:
    """Повернути KPI продажів, канали, локації, топ-товари й low-stock alerts."""
    return admin_service.get_sales_analytics(user, location_id=location_id)
