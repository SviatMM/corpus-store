"""HTTP-маршрути замовлень: ACID-чекаут, історія, PSP-оплата і скасування."""

from fastapi import APIRouter, BackgroundTasks

from routers.deps import CurrentUser
from schemas.order import CheckoutRequest, OrderTrackRequest, PayOrderRequest
from schemas.responses import (
    BankSessionResponse,
    CancelOrderResponse,
    CheckoutOrderResponse,
    OrderListResponse,
    OrderTrackResponse,
    PayOrderResponse,
    RepeatOrderResponse,
)
from services import order_service, outbox_relay

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])


@router.post(
    "",
    status_code=201,
    response_model=CheckoutOrderResponse,
    response_model_exclude_unset=True,
)
def create_order_route(
    user: CurrentUser,
    background_tasks: BackgroundTasks,
    body: CheckoutRequest | None = None,
) -> dict:
    """Оформити замовлення в ACID: доставка зі Складу або самовивіз із Магазину."""
    # 1. Фіксуємо замовлення й подію order.created в одній транзакції PostgreSQL
    result = order_service.create_order(user["id"], body or CheckoutRequest())

    # 2. У serverless-режимі запускаємо неблокуючий inline-дренаж подій у CRM
    if outbox_relay.should_inline_flush():
        background_tasks.add_task(outbox_relay.flush_crm_outbox_best_effort)
    return result


@router.post(
    "/track",
    response_model=OrderTrackResponse,
)
def track_order_route(body: OrderTrackRequest) -> dict:
    """Публічне відстеження замовлення за номером і контактом (email або телефон)."""
    return order_service.track_guest_order(body)


@router.get(
    "",
    response_model=OrderListResponse,
    response_model_exclude_unset=True,
)
def list_orders_route(user: CurrentUser) -> dict:
    """Повернути історію замовлень тільки поточного автентифікованого покупця."""
    return order_service.list_orders(user["id"])


@router.post("/{order_id}/bank-session", response_model=BankSessionResponse)
def create_bank_session_route(order_id: int, user: CurrentUser) -> dict:
    """Створити платіжний інвойс у незалежному сервісі CORPUS BANK (:8101)."""
    return order_service.create_bank_session(user["id"], user["email"], order_id)


@router.post(
    "/{order_id}/pay",
    response_model=PayOrderResponse,
    response_model_exclude_unset=True,
)
def pay_order_route(
    order_id: int,
    user: CurrentUser,
    body: PayOrderRequest | None = None,
) -> dict:
    """Оплатити замовлення через тестовий шлюз (Bogus Bank), видати ПРРО і ТТН."""
    return order_service.pay_order(user["id"], order_id, body)


@router.post(
    "/{order_id}/cancel",
    response_model=CancelOrderResponse,
    response_model_exclude_unset=True,
)
def cancel_order_route(order_id: int, user: CurrentUser) -> dict:
    """Скасувати власне замовлення і повернути залишок у вихідну локацію."""
    return order_service.cancel_user_order(user["id"], order_id)


@router.post(
    "/{order_id}/repeat",
    response_model=RepeatOrderResponse,
    response_model_exclude_unset=True,
)
def repeat_order_route(order_id: int, user: CurrentUser) -> dict:
    """Повторити власне замовлення: додати доступні позиції в кошик покупця."""
    return order_service.repeat_user_order(user["id"], order_id)
