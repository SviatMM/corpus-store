"""HTTP-маршрути замовлень: ACID-чекаут, історія, PSP-оплата і скасування."""

from fastapi import APIRouter

from routers.deps import CurrentUser
from schemas.order import CheckoutRequest, PayOrderRequest
from services import order_service

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])


@router.post("", status_code=201)
def create_order_route(
    user: CurrentUser,
    body: CheckoutRequest | None = None,
) -> dict:
    """Оформити замовлення в ACID: доставка зі Складу або самовивіз із Магазину."""
    return order_service.create_order(user["id"], body or CheckoutRequest())


@router.get("")
def list_orders_route(user: CurrentUser) -> dict:
    """Повернути історію замовлень тільки поточного автентифікованого покупця."""
    return order_service.list_orders(user["id"])


@router.post("/{order_id}/bank-session")
def create_bank_session_route(order_id: int, user: CurrentUser) -> dict:
    """Створити платіжний інвойс у незалежному сервісі CORPUS BANK (:8101)."""
    return order_service.create_bank_session(user["id"], user["email"], order_id)


@router.post("/{order_id}/pay")
def pay_order_route(
    order_id: int,
    user: CurrentUser,
    body: PayOrderRequest | None = None,
) -> dict:
    """Оплатити замовлення через тестовий шлюз (Bogus Bank), видати ПРРО і ТТН."""
    return order_service.pay_order(user["id"], order_id, body)


@router.post("/{order_id}/cancel")
def cancel_order_route(order_id: int, user: CurrentUser) -> dict:
    """Скасувати власне замовлення і повернути залишок у вихідну локацію."""
    return order_service.cancel_user_order(user["id"], order_id)


@router.post("/{order_id}/repeat")
def repeat_order_route(order_id: int, user: CurrentUser) -> dict:
    """Повторити власне замовлення: додати доступні позиції в кошик покупця."""
    return order_service.repeat_user_order(user["id"], order_id)
