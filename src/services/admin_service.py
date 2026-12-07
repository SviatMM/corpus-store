"""Сервіс бек-офісу менеджера й адміна: POS-замовлення, статуси, клієнти, RBAC."""

import logging

from core.exceptions import ForbiddenError, StoreError
from repositories import admin_repo, order_repo
from schemas.admin import (
    AdminUserUpdateRequest,
    OrderStatusUpdateRequest,
    PosOrderRequest,
)
from services import bank_client

logger = logging.getLogger("corpus.admin_service")


def list_admin_orders(
    actor: dict,
    *,
    status: str | None = None,
    location_id: int | None = None,
    channel: str | None = None,
) -> dict:
    """Повернути замовлення бек-офісу із суворим обмеженням менеджера його простором."""
    # 1. Визначаємо дозволену область локацій для менеджера або адміністратора
    if actor.get("role") == "manager":
        staff_loc = actor.get("location_id")
        if staff_loc is None:
            raise ForbiddenError("За менеджером не закріплено фізичний простір")
        if location_id is not None and location_id != staff_loc:
            raise ForbiddenError(
                "Менеджер має доступ лише до замовлень свого закріпленого простору"
            )
        effective_loc_id = staff_loc
    else:
        effective_loc_id = location_id

    # 2. Завантажуємо збагачені замовлення й повертаємо разом із scope_location_id
    orders = admin_repo.list_admin_orders(
        status=status,
        location_id=effective_loc_id,
        channel=channel,
    )
    return {
        "orders": orders,
        "scope_location_id": effective_loc_id,
    }


def create_pos_order(actor: dict, req: PosOrderRequest) -> dict:
    """Перевірити права простору й створити POS- або телефонне замовлення."""
    # 1. Для самовивозу/POS контролюємо закріплений простір менеджера
    effective_location_id = req.location_id
    if req.fulfillment_type == "pickup":
        if actor.get("role") == "manager":
            staff_loc = actor.get("location_id")
            if staff_loc is None:
                raise ForbiddenError("За менеджером не закріплено фізичний простір")
            if req.location_id is not None and req.location_id != staff_loc:
                raise ForbiddenError(
                    "Менеджер може оформлювати POS-замовлення лише у своєму просторі"
                )
            effective_location_id = staff_loc
        elif effective_location_id is None:
            raise StoreError("Оберіть фізичний простір для POS-продажу або самовивозу")

    # 2. Створюємо замовлення в одній ACID-транзакції
    order = admin_repo.create_pos_order(
        actor,
        req,
        effective_location_id=effective_location_id,
    )

    # 3. Повертаємо підтвердження і повний JSON замовлення
    if req.payment_method == "pos_terminal":
        msg = f"POS-замовлення №{order['id']} оплачено через термінал і фіскалізовано."
    else:
        msg = f"Замовлення №{order['id']} оформлено ({req.channel.upper()}, COD)."
    return {
        "message": msg,
        "order": order,
    }


def update_order_status(
    actor: dict,
    order_id: int,
    req: OrderStatusUpdateRequest,
) -> dict:
    """Змінити статус замовлення з перевіркою прав, видачею ПРРО й рефандом банку."""
    # 1. Проводимо атомарне оновлення статусу в PostgreSQL
    order = admin_repo.update_order_status(
        order_id,
        actor,
        new_status=req.status,
        mark_paid=req.mark_paid,
    )

    # 2. Якщо скасовано оплачене через CORPUS BANK замовлення — повертаємо кошти
    bank_refund = None
    bank_refund_status: str | None = None
    payment = order.get("payment") or {}
    if (
        req.status == "cancelled"
        and order.get("status") == "refunded"
        and payment.get("provider") == "corpus_bank"
        and payment.get("provider_payment_id")
    ):
        invoice_id = str(payment["provider_payment_id"])
        refund_reason = (
            f"Скасування замовлення №{order_id} персоналом "
            f"({actor.get('role', 'staff')})"
        )
        try:
            bank_refund = bank_client.refund_bank_invoice(
                invoice_id=invoice_id,
                reason=refund_reason,
            )
            bank_refund_status = "succeeded"
        except StoreError as exc:
            logger.warning(
                "Не вдалося повернути кошти в CORPUS BANK для замовлення #%s: %s",
                order_id,
                exc.message,
            )
            order_repo.record_refund_retry_outbox(
                order_id=order_id,
                invoice_id=invoice_id,
                reason=refund_reason,
                error=exc.message,
            )
            bank_refund_status = "failed_queued_for_retry"

    # 3. Повертаємо оновлену картку замовлення та деталі банківського рефанду
    result = {
        "message": f"Статус замовлення №{order_id} оновлено на «{order['status']}».",
        "order": order,
        "bank_refund": bank_refund,
    }
    if bank_refund_status is not None:
        result["bank_refund_status"] = bank_refund_status
    return result


def search_customers(query: str = "") -> dict:
    """Пошук клієнтів за email, ПІБ або телефоном для швидкого POS-оформлення."""
    return {"customers": admin_repo.search_customers(query=query)}


def list_users() -> dict:
    """Повернути список усіх користувачів і персоналу для панелі адміністратора."""
    return {"users": admin_repo.list_all_users()}


def update_user(
    actor: dict,
    user_id: int,
    req: AdminUserUpdateRequest,
) -> dict:
    """Оновити роль, локацію, VIP-статус або активність користувача (без self-lock)."""
    # 1. Захищаємо адміністратора від випадкового самопониження або самодеактивації
    if user_id == actor["id"]:
        if req.role is not None and req.role != "admin":
            raise StoreError("Адміністратор не може знизити власну роль")
        if req.is_active is False:
            raise StoreError("Адміністратор не може деактивувати власний акаунт")

    # 2. Оновлюємо поля користувача в PostgreSQL
    updated = admin_repo.update_user_admin(
        user_id,
        role=req.role,
        location_id=req.location_id,
        update_location="location_id" in req.model_fields_set,
        customer_tier=req.customer_tier,
        is_active=req.is_active,
    )
    return {"user": updated}
