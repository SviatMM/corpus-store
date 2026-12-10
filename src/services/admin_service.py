"""Сервіс бек-офісу менеджера й адміна: POS-замовлення, статуси, клієнти, RBAC."""

import logging
from datetime import datetime
from decimal import Decimal

from core.exceptions import ConflictError, ForbiddenError, NotFoundError, StoreError
from repositories import admin_repo, audit_repo, order_repo
from schemas.admin import (
    AdminUserUpdateRequest,
    OrderStatusUpdateRequest,
    PosOrderRequest,
)
from services import bank_client

logger = logging.getLogger("corpus.admin_service")

BANK_RECONCILIATION_WINDOW = 25


def _parse_iso_datetime(raw: object) -> datetime | None:
    """Безпечно розпарсити ISO-8601 мітку часу для порівняння вікна звірки."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip())
    except ValueError:
        return None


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


def search_customers(
    actor: dict | None = None,
    *,
    query: str = "",
) -> dict:
    """Пошук клієнтів за email, ПІБ або телефоном із RBAC-областю менеджера."""
    # 1. Для менеджера обмежуємо пошук клієнтами із замовленнями в його просторі
    location_id: int | None = None
    if actor is not None and actor.get("role") == "manager":
        staff_loc = actor.get("location_id")
        if staff_loc is None:
            raise ForbiddenError("За менеджером не закріплено фізичний простір")
        location_id = staff_loc

    # 2. Повертаємо відфільтрований список клієнтів для POS-оформлення
    return {
        "customers": admin_repo.search_customers(
            query=query,
            actor=actor,
            location_id=location_id,
        )
    }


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

    # 2. Оновлюємо поля користувача в PostgreSQL із записом у audit_logs
    updated = admin_repo.update_user_admin(
        user_id,
        role=req.role,
        location_id=req.location_id,
        update_location="location_id" in req.model_fields_set,
        customer_tier=req.customer_tier,
        is_active=req.is_active,
        actor=actor,
    )
    return {"user": updated}


def get_bank_reconciliation(*, limit: int = BANK_RECONCILIATION_WINDOW) -> dict:
    """Звірити платежі CORPUS BANK між store_db і bank_db та показати ретраї."""
    # 1. Завантажуємо локальні платежі corpus_bank у вікні банку й чергу ретраїв
    effective_limit = max(1, min(int(limit), BANK_RECONCILIATION_WINDOW))
    store_payments = admin_repo.get_store_bank_payments(limit=effective_limit)
    pending_retries = admin_repo.list_pending_refund_outbox()

    # 2. Отримуємо живий дашборд CORPUS BANK; при офлайні повертаємо degrade-відповідь
    try:
        dashboard = bank_client.fetch_bank_dashboard()
    except StoreError as exc:
        logger.warning("Звірка з CORPUS BANK у режимі offline: %s", exc.message)
        return {
            "bank_online": False,
            "bank_error": exc.message,
            "ledger_checksum": None,
            "checked_count": len(store_payments),
            "mismatches": [],
            "pending_retries": pending_retries,
        }

    # 3. Індексуємо інвойси банку за invoice_id (O(1)) і визначаємо межу вікна
    raw_bank_invoices = dashboard.get("invoices", [])
    bank_invoices = {str(inv["invoice_id"]): inv for inv in raw_bank_invoices}
    oldest_bank_ts: datetime | None = None
    if len(raw_bank_invoices) >= BANK_RECONCILIATION_WINDOW:
        parsed_bank_times = [
            ts
            for inv in raw_bank_invoices
            if (ts := _parse_iso_datetime(inv.get("created_at"))) is not None
        ]
        if parsed_bank_times:
            oldest_bank_ts = min(parsed_bank_times)

    checked_count = 0
    mismatches: list[dict] = []

    for pay in store_payments:
        inv_id = str(pay["provider_payment_id"] or "").strip()
        store_ord = pay["order_status"]
        store_pay = pay["payment_status"]

        if (
            inv_id.startswith("PSP-")
            and store_pay in ("pending", "failed")
            and store_ord in ("pending", "cancelled", "expired")
        ):
            continue

        bank_inv = bank_invoices.get(inv_id)
        if bank_inv is None and oldest_bank_ts is not None:
            pay_ts = _parse_iso_datetime(pay.get("created_at"))
            if pay_ts is not None and pay_ts < oldest_bank_ts:
                continue

        checked_count += 1
        if bank_inv is None:
            mismatches.append(
                {
                    "order_id": pay["order_id"],
                    "invoice_id": inv_id,
                    "customer_email": pay["customer_email"],
                    "order_total": pay["order_total"],
                    "store_order_status": store_ord,
                    "store_payment_status": store_pay,
                    "bank_status": None,
                    "bank_amount": None,
                    "issue": "missing_in_bank",
                    "reason": "Інвойс відсутній серед останніх записів CORPUS BANK",
                    "created_at": pay["created_at"],
                }
            )
            continue

        bank_status = str(bank_inv.get("status") or "")
        store_is_refunded = store_ord == "refunded" or store_pay == "refunded"
        store_is_paid = not store_is_refunded and (
            store_pay == "succeeded"
            or store_ord in ("paid", "packing", "shipped", "delivered")
        )
        store_is_pending = store_ord == "pending" and store_pay == "pending"
        store_is_closed_unpaid = (
            store_ord in ("cancelled", "expired") or store_pay == "failed"
        )

        issue: str | None = None
        reason: str | None = None
        if store_is_paid and bank_status != "paid":
            issue = "status_mismatch"
            reason = (
                f"У магазині замовлення оплачено ({store_ord}/{store_pay}), "
                f"а у банку статус «{bank_status}»"
            )
        elif store_is_refunded and bank_status != "refunded":
            issue = "refund_mismatch"
            reason = (
                f"У магазині оформлено повернення ({store_ord}/{store_pay}), "
                f"а у банку статус «{bank_status}»"
            )
        elif store_is_pending and bank_status == "paid":
            issue = "missed_webhook"
            reason = (
                "У банку інвойс оплачено (paid), але в магазині замовлення досі pending"
            )
        elif store_is_closed_unpaid and bank_status == "paid":
            issue = "late_payment_unrefunded"
            reason = (
                f"У магазині замовлення у статусі «{store_ord}», "
                "але в банку кошти списано (paid)"
            )
        elif abs(
            Decimal(str(pay["order_total"])) - Decimal(str(bank_inv["amount"]))
        ) > Decimal("0.01"):
            issue = "amount_mismatch"
            reason = (
                f"Сума в магазині ({pay['order_total']} грн) не збігається "
                f"з інвойсом банку ({bank_inv['amount']} грн)"
            )

        if issue is not None:
            mismatches.append(
                {
                    "order_id": pay["order_id"],
                    "invoice_id": inv_id,
                    "customer_email": pay["customer_email"],
                    "order_total": pay["order_total"],
                    "store_order_status": store_ord,
                    "store_payment_status": store_pay,
                    "bank_status": bank_status,
                    "bank_amount": bank_inv.get("amount"),
                    "issue": issue,
                    "reason": reason,
                    "created_at": pay["created_at"],
                }
            )

    # 4. Повертаємо результат звірки, контрольну суму ledger і чергу ретраїв
    return {
        "bank_online": True,
        "ledger_checksum": dashboard.get("ledger_checksum"),
        "checked_count": checked_count,
        "mismatches": mismatches,
        "pending_retries": pending_retries,
    }


def retry_refund_outbox_event(event_id: str) -> dict:
    """Повторно виконати банківський рефанд за подією outbox і позначити published."""
    # 1. Завантажуємо подію outbox і перевіряємо її тип, статус та invoice_id
    event = admin_repo.get_outbox_event(event_id)
    if event is None:
        raise NotFoundError("Подію повторного рефанду не знайдено")
    if event["event_type"] not in (
        "payment.refund_retry_required",
        "payment.late_webhook_refund_needed",
    ):
        raise StoreError("Обрана подія outbox не є запитом на банківський рефанд")
    if event["status"] == "published":
        raise ConflictError("Повернення коштів за цією подією вже виконано")

    payload = event.get("payload") or {}
    invoice_id = str(payload.get("invoice_id") or "").strip()
    if not invoice_id:
        raise StoreError("У події outbox відсутній ідентифікатор інвойсу (invoice_id)")
    reason = str(
        payload.get("reason")
        or f"Повторний рефанд адміністратором (замовлення №{event['aggregate_id']})"
    ).strip()

    # 2. Викликаємо ідемпотентний рефанд у CORPUS BANK і закриваємо задачу в outbox
    bank_refund = bank_client.refund_bank_invoice(
        invoice_id=invoice_id,
        reason=reason,
    )
    admin_repo.mark_outbox_event_published(event["id"])

    # 3. Повертаємо підтвердження виконання рефанду
    return {
        "ok": True,
        "event_id": event["id"],
        "bank_refund": bank_refund,
    }


def get_sales_analytics(
    actor: dict,
    *,
    location_id: int | None = None,
) -> dict:
    """Повернути аналітику продажів і low-stock alerts з RBAC-областю менеджера."""
    # 1. Обмежуємо менеджера його простором, а адміну дозволяємо глобальний зріз
    if actor.get("role") == "manager":
        staff_loc = actor.get("location_id")
        if staff_loc is None:
            raise ForbiddenError("За менеджером не закріплено фізичний простір")
        if location_id is not None and location_id != staff_loc:
            raise ForbiddenError(
                "Менеджер має доступ лише до аналітики свого закріпленого простору"
            )
        effective_loc_id = staff_loc
    else:
        effective_loc_id = location_id

    # 2. Виконуємо SQL-агрегації й додаємо scope_location_id у відповідь
    analytics = admin_repo.get_sales_analytics(location_id=effective_loc_id)
    return {
        **analytics,
        "scope_location_id": effective_loc_id,
    }


def get_order_status_history(actor: dict, order_id: int) -> dict:
    """Повернути хронологічну історію статусів замовлення з перевіркою RBAC-простору."""
    # 1. Завантажуємо метадані локації замовлення та перевіряємо існування (404)
    meta = audit_repo.get_order_scope_meta(order_id)
    if meta is None:
        raise NotFoundError("Замовлення не знайдено")

    # 2. Обмежуємо менеджера виключно замовленнями його закріпленого простору (403)
    if actor.get("role") == "manager":
        staff_loc = actor.get("location_id")
        if staff_loc is None:
            raise ForbiddenError("За менеджером не закріплено фізичний простір")
        order_loc_id = meta["fulfillment_location_id"] or meta["source_location_id"]
        if order_loc_id != staff_loc:
            raise ForbiddenError(
                "Менеджер має доступ лише до історії замовлень свого простору"
            )

    # 3. Повертаємо впорядкований перелік переходів order_status_history
    return {
        "order_id": order_id,
        "history": audit_repo.list_order_status_history(order_id),
    }


def list_audit_logs(
    *,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Повернути пагінований журнал дій персоналу audit_logs (лише для адміна)."""
    # 1. Обмежуємо параметри пагінації та завантажуємо сторінку й загальну кількість
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    logs = audit_repo.list_audit_logs(
        entity_type=entity_type,
        action=action,
        limit=safe_limit,
        offset=safe_offset,
    )
    total = audit_repo.count_audit_logs(
        entity_type=entity_type,
        action=action,
    )
    return {
        "logs": logs,
        "total": total,
        "limit": safe_limit,
        "offset": safe_offset,
    }
