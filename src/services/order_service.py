"""Сервіс замовлень (Strategy доставки/самовивозу, ACID-чекаут, оплата, відміна)."""

import hmac
import json
import logging
from decimal import Decimal, InvalidOperation

from core import config as app_config
from core.exceptions import (
    ForbiddenError,
    NotFoundError,
    StoreError,
    UnauthorizedError,
)
from logic.fulfillment import (
    FulfillmentStrategy,
    StorePickupStrategy,
    WarehouseDeliveryStrategy,
    get_fulfillment_strategy,
)
from repositories import order_repo
from schemas.order import CheckoutRequest, OrderTrackRequest, PayOrderRequest
from services import bank_client
from services.cart_service import get_cart_snapshot

logger = logging.getLogger("corpus.order_service")

SANDBOX_PROVIDERS: frozenset[str] = frozenset(
    {
        "bogus_bank_sandbox",
        "monobank_sandbox",
        "liqpay_sandbox",
        "stripe_sandbox",
    }
)

__all__ = [
    "SANDBOX_PROVIDERS",
    "FulfillmentStrategy",
    "StorePickupStrategy",
    "WarehouseDeliveryStrategy",
    "cancel_user_order",
    "create_bank_session",
    "create_order",
    "get_fulfillment_strategy",
    "list_orders",
    "pay_order",
    "process_bank_webhook",
    "repeat_user_order",
    "track_guest_order",
]


def create_order(user_id: int, req: CheckoutRequest) -> dict:
    """Оформити замовлення за обраною стратегією доставки, самовивозу й оплати."""
    # 1. Визначаємо стратегію виконання та блокуємо sandbox-провайдерів у production
    strategy = get_fulfillment_strategy(req.fulfillment_type)
    resolved_provider = "cod" if req.payment_method == "cod" else req.provider
    if (
        app_config.settings.app_env == "production"
        and resolved_provider in SANDBOX_PROVIDERS
    ):
        raise ForbiddenError(
            f"Тестовий платіжний провайдер «{resolved_provider}» "
            "заборонений у production-середовищі"
        )
    order = order_repo.checkout_order(
        user_id,
        promo_code=req.promo_code,
        address_id=req.address_id,
        idempotency_key=req.idempotency_key,
        provider=resolved_provider,
        payment_method=req.payment_method,
        fulfillment_type=strategy.mode,
        pickup_location_id=req.pickup_location_id,
        carrier=req.carrier,
        delivery_city=req.delivery_city,
        delivery_branch=req.delivery_branch,
        recipient_name=req.recipient_name,
        city_ref=req.city_ref,
        warehouse_ref=req.warehouse_ref,
        street_ref=req.street_ref,
        building=req.building,
        apartment=req.apartment,
        recipient_last_name=req.recipient_last_name,
        recipient_first_name=req.recipient_first_name,
        recipient_middle_name=req.recipient_middle_name,
        recipient_phone=req.recipient_phone,
        save_address=req.save_address,
    )

    # 2. Повертаємо створене замовлення, повідомлення і порожній знімок кошика
    if req.payment_method == "cod":
        msg = f"Замовлення №{order['id']} підтверджено (оплата при отриманні)."
    else:
        src_name = (order.get("shipment") or {}).get("source_location_name", "Склад")
        msg = f"Замовлення №{order['id']} створено! Резерв у «{src_name}»."
    return {
        "message": msg,
        "order": order,
        "cart": get_cart_snapshot(user_id),
    }


def list_orders(user_id: int) -> dict:
    """Повернути історію замовлень тільки поточного автентифікованого покупця."""
    return {"orders": order_repo.load_user_orders(user_id)}


def pay_order(
    user_id: int,
    order_id: int,
    req: PayOrderRequest | None = None,
) -> dict:
    """Провести тестову банківську оплату (approve/decline) і повернути замовлення."""
    # 1. У production-середовищі повністю блокуємо sandbox-оплату (/pay)
    if app_config.settings.app_env == "production":
        raise ForbiddenError(
            "Тестова sandbox-оплата заборонена у production-середовищі"
        )

    # 2. Оновлюємо платіж, залишок, ТТН/код і ПРРО в одній ACID-транзакції
    outcome = req.outcome if req is not None else "approve"
    test_scenario = req.test_scenario if req is not None else None
    paid = order_repo.pay_order_sandbox(
        user_id,
        order_id,
        outcome=outcome,
        test_scenario=test_scenario,
    )

    # 3. Повертаємо деталі оплати разом з актуальною історією замовлень
    return {
        "paid": paid,
        "orders": order_repo.load_user_orders(user_id),
    }


def create_bank_session(user_id: int, user_email: str, order_id: int) -> dict:
    """Створити платіжну сесію в незалежному сервісі CORPUS BANK для замовлення."""
    # 1. Перевіряємо власника і статус pending замовлення в store_db
    order_meta = order_repo.get_order_for_bank_session(user_id, order_id)

    # 2. Створюємо ідемпотентний інвойс у CORPUS BANK через X-Merchant-Key
    invoice = bank_client.create_bank_invoice(
        order_id=order_id,
        amount=order_meta["total"],
        customer_email=user_email,
        description=f"CORPUS TERRAE · Замовлення №{order_id}",
    )

    # 3. Прив'язуємо UUID-інвойсу до платежу в store_db і повертаємо URL оплати
    order_repo.attach_bank_invoice(order_id, invoice["invoice_id"])
    return {
        "order_id": order_id,
        "invoice_id": invoice["invoice_id"],
        "amount": invoice["amount"],
        "status": invoice["status"],
        "payment_url": invoice["payment_url"],
        "bank_dashboard_url": app_config.settings.bank_public_url,
    }


def process_bank_webhook(
    raw_body: bytes,
    signature: str,
    timestamp: str | None = None,
) -> dict:
    """Перевірити Timestamp-HMAC підпис CORPUS BANK і закрити оплату замовлення."""
    # 1. Верифікуємо криптографічний підпис вебхука та вікно свіжості (±300 с)
    if not bank_client.verify_bank_webhook_signature(
        raw_body,
        signature,
        timestamp=timestamp,
    ):
        raise UnauthorizedError(
            "Недійсний HMAC-SHA256 підпис або timestamp вебхука CORPUS BANK"
        )

    # 2. Парсимо JSON-подію, валідуємо поля та проводимо ACID-оновлення в store_db
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        order_id = int(payload["external_order_id"])
        invoice_id = str(payload["invoice_id"]).strip()
        event_type = str(payload["event_type"])
    except Exception as exc:
        raise StoreError("Некоректне тіло вебхука CORPUS BANK", 400) from exc

    if not invoice_id:
        raise StoreError("Відсутній ідентифікатор інвойсу у вебхуку CORPUS BANK", 400)

    webhook_amount: Decimal | None = None
    if payload.get("amount") is not None:
        try:
            webhook_amount = Decimal(str(payload["amount"]))
        except (InvalidOperation, ValueError) as exc:
            raise StoreError("Некоректна сума у вебхуку CORPUS BANK", 400) from exc
        if not webhook_amount.is_finite():
            raise StoreError("Некоректна сума у вебхуку CORPUS BANK", 400)

    result = order_repo.settle_order_from_bank_webhook(
        order_id=order_id,
        invoice_id=invoice_id,
        event_type=event_type,
        amount=webhook_amount,
        bank_receipt_code=payload.get("bank_receipt_code"),
        reason=payload.get("reason"),
    )

    # 3. Якщо оплата прийшла після скасування або закінчення резерву — повертаємо кошти
    if result.get("refund_needed") and result.get("invoice_id"):
        late_invoice_id = str(result["invoice_id"])
        if result.get("skipped_status") == "cancelled":
            refund_reason = (
                f"Автоповернення: замовлення №{order_id} "
                "було скасовано до підтвердження оплати"
            )
        else:
            refund_reason = (
                f"Автоповернення: резерв замовлення №{order_id} "
                "минув до підтвердження оплати"
            )
        try:
            result["bank_refund"] = bank_client.refund_bank_invoice(
                invoice_id=late_invoice_id,
                reason=refund_reason,
            )
            result["bank_refund_status"] = "succeeded"
        except StoreError as exc:
            logger.warning(
                "Не вдалося виконати авто-рефанд у CORPUS BANK для замовлення #%s: %s",
                order_id,
                exc.message,
            )
            order_repo.record_refund_retry_outbox(
                order_id=order_id,
                invoice_id=late_invoice_id,
                reason=refund_reason,
                error=exc.message,
            )
            result["bank_refund_status"] = "failed_queued_for_retry"

    return result


def cancel_user_order(user_id: int, order_id: int) -> dict:
    """Скасувати замовлення, повернути залишки та (для CORPUS BANK) кошти на картку."""
    # 1. Скасовуємо замовлення та відновлюємо inventory у вихідній локації
    cancelled = order_repo.cancel_order(user_id, order_id)

    # 2. Якщо замовлення було оплачено через CORPUS BANK — повертаємо гроші на картку
    bank_refund = None
    bank_refund_status: str | None = None
    if (
        cancelled.get("status") == "refunded"
        and cancelled.get("payment_provider") == "corpus_bank"
        and cancelled.get("provider_payment_id")
    ):
        invoice_id = str(cancelled["provider_payment_id"])
        refund_reason = f"Скасування замовлення №{order_id} покупцем"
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

    # 3. Повертаємо скасоване замовлення, деталі рефанду й оновлену історію покупця
    result: dict[str, object] = {
        "order": cancelled,
        "bank_refund": bank_refund,
        "orders": order_repo.load_user_orders(user_id),
    }
    if bank_refund_status is not None:
        result["bank_refund_status"] = bank_refund_status
    return result


def repeat_user_order(user_id: int, order_id: int) -> dict:
    """Повторити власне замовлення покупця: додати доступні позиції в кошик."""
    # 1. Перевіряємо власника замовлення й додаємо доступні SKU до cart_items
    repeated = order_repo.repeat_order_to_cart(user_id, order_id)

    # 2. Повертаємо статистику доданих/пропущених SKU разом зі свіжим кошиком
    return {
        "added_count": repeated["added_count"],
        "skipped": repeated["skipped"],
        "order_id": repeated["order_id"],
        "cart": get_cart_snapshot(user_id),
    }


def _extract_phone_last9(raw: str | None) -> str:
    """Витягнути останні 9 цифр телефонного номера для порівняння без коду країни."""
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    return digits[-9:] if len(digits) >= 9 else ""


def _matches_order_contact(
    contact: str,
    *,
    customer_email: str | None,
    customer_phone: str | None,
    recipient_phone: str | None,
) -> bool:
    """Перевірити збіг email (без регістру) або останніх 9 цифр телефону."""
    clean = contact.strip()
    if "@" in clean:
        expected_email = (customer_email or "").strip().lower()
        return bool(expected_email) and hmac.compare_digest(
            clean.lower(), expected_email
        )

    contact_last9 = _extract_phone_last9(clean)
    if not contact_last9:
        return False

    for candidate in (customer_phone, recipient_phone):
        cand_last9 = _extract_phone_last9(candidate)
        if cand_last9 and hmac.compare_digest(contact_last9, cand_last9):
            return True
    return False


def _extract_safe_city(
    delivery_city: str | None,
    city_and_branch: str | None,
    source_city: str | None,
    fulfillment_type: str | None,
) -> str | None:
    """Повернути виключно назву міста без вулиці, відділення чи номера квартири."""
    if fulfillment_type == "pickup":
        return (source_city or delivery_city or "").strip() or None
    if delivery_city and delivery_city.strip():
        return delivery_city.strip()
    if city_and_branch and "," in city_and_branch:
        prefix = city_and_branch.split(",", 1)[0].strip()
        return prefix or None
    return None


def track_guest_order(req: OrderTrackRequest) -> dict:
    """Повернути безпечний статус замовлення для трекінгу без витоку PII (404)."""
    # 1. Завантажуємо замовлення й перевіряємо контакт з однаковим 404 проти перебору
    record = order_repo.find_order_for_tracking(req.order_id)
    if record is None or not _matches_order_contact(
        req.contact,
        customer_email=record.get("customer_email"),
        customer_phone=record.get("customer_phone"),
        recipient_phone=record.get("recipient_phone"),
    ):
        raise NotFoundError("Замовлення не знайдено або контакт не збігається")

    # 2. Формуємо відповідь лише з безпечними даними (без адреси, email і телефону)
    safe_city = _extract_safe_city(
        record.get("delivery_city"),
        record.get("city_and_branch"),
        record.get("source_city"),
        record.get("fulfillment_type"),
    )
    safe_items = [
        {
            "name": item["product_name"],
            "size": item["size_and_color"],
            "qty": int(item["quantity"]),
            "price": float(Decimal(str(item["unit_price"])).quantize(Decimal("0.01"))),
        }
        for item in record.get("items", [])
    ]
    safe_total = float(Decimal(str(record["total"])).quantize(Decimal("0.01")))
    return {
        "order_id": int(record["order_id"]),
        "status": record["status"],
        "created_at": record["created_at"],
        "fulfillment_type": record.get("fulfillment_type"),
        "carrier": record.get("carrier"),
        "tracking_number": record.get("tracking_number"),
        "delivery_city": safe_city,
        "items": safe_items,
        "total": safe_total,
        "status_history": record.get("status_history", []),
    }
