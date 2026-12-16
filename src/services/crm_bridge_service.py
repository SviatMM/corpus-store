"""Сервіс-міст CORPUS TERRAE ↔ CORPUS CRM: Back-in-Stock, тікети, backfill, VIP."""

import hashlib
import json
import logging

from core.config import settings
from core.exceptions import NotFoundError, StoreError, UnauthorizedError
from repositories import crm_outbox_repo
from schemas.crm import SupportTicketCreateRequest
from services import crm_client, outbox_relay

logger = logging.getLogger("corpus.crm_bridge")


def subscribe_back_in_stock(user: dict, variant_id: int) -> dict:
    """Перевірити опублікований SKU в store_db і зберегти підписку в CORPUS CRM."""
    # 1. Завантажуємо метадані опублікованого SKU (чернетки відхиляємо як 404)
    meta = crm_outbox_repo.get_published_variant_meta(variant_id)
    if meta is None:
        raise NotFoundError(f"SKU-варіант #{variant_id} не знайдено")

    # 2. Передаємо підписку у незалежний сервіс CORPUS CRM
    return crm_client.subscribe_back_in_stock(
        {
            "external_user_id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "phone": user.get("phone"),
            "tier": user.get("customer_tier") or "standard",
            "variant_id": meta["variant_id"],
            "sku": meta["sku"],
            "product_id": meta["product_id"],
            "product_name": meta["product_name"],
            "size": meta["size"],
            "color": meta["color"],
        }
    )


def list_back_in_stock(user_id: int) -> dict:
    """Повернути активні підписки Back-in-Stock поточного покупця."""
    return crm_client.list_customer_back_in_stock(user_id)


def unsubscribe_back_in_stock(user_id: int, variant_id: int) -> dict:
    """Скасувати підписку Back-in-Stock поточного покупця."""
    return crm_client.unsubscribe_back_in_stock(user_id, variant_id)


def create_support_ticket(user: dict, req: SupportTicketCreateRequest) -> dict:
    """Перевірити власника замовлення (IDOR) і створити тікет у CORPUS CRM."""
    # 1. Якщо клієнт прив'язав замовлення — перевіряємо, що воно належить йому
    if req.order_id is not None and not crm_outbox_repo.verify_order_belongs_to_user(
        user["id"], req.order_id
    ):
        raise NotFoundError("Замовлення не знайдено або воно належить іншому покупцю")

    # 2. Створюємо тікет у CORPUS CRM від імені авторизованого покупця
    return crm_client.create_support_ticket(
        {
            "external_user_id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "phone": user.get("phone"),
            "tier": user.get("customer_tier") or "standard",
            "external_order_id": req.order_id,
            "subject": req.subject,
            "category": req.category,
            "message": req.message,
        }
    )


def list_support_tickets(user_id: int) -> dict:
    """Повернути звернення поточного клієнта з CORPUS CRM."""
    return crm_client.list_customer_tickets(user_id)


def reply_support_ticket(user: dict, ticket_id: int, body: str) -> dict:
    """Надіслати відповідь клієнта у його власний тікет в CORPUS CRM."""
    return crm_client.reply_customer_ticket(
        ticket_id,
        {
            "external_user_id": user["id"],
            "sender_name": user["full_name"],
            "body": body,
        },
    )


def list_support_notifications(user_id: int) -> dict:
    """Повернути персональні сповіщення клієнта з CORPUS CRM."""
    return crm_client.list_customer_notifications(user_id)


def run_crm_backfill() -> dict:
    """Синхронізувати всіх покупців і їхній оплачений LTV із store_db у CORPUS CRM."""
    # 1. Будуємо точний знімок покупців із PostgreSQL store_db
    customers = crm_outbox_repo.load_backfill_customers_snapshot()

    # 2. Відправляємо пакетний backfill у CORPUS CRM і повертаємо підсумок
    result = crm_client.sync_backfill_customers(customers)
    return {
        **result,
        "crm_public_url": settings.crm_public_url,
    }


def run_crm_orders_sync(limit: int = 500) -> dict:
    """Синхронізувати історичні замовлення store_db у RO-проєкцію crm_orders."""
    # 1. Збираємо знімок замовлень разом із позиціями та статусом оплати
    orders = crm_outbox_repo.load_backfill_orders_snapshot(limit=limit)

    # 2. Відправляємо пакетний backfill у CORPUS CRM
    result = crm_client.sync_orders_backfill(orders)
    return {
        **result,
        "sent_orders": len(orders),
        "crm_public_url": settings.crm_public_url,
    }


def run_crm_supply_sync(limit: int = 500) -> dict:
    """Синхронізувати поставки та погрузки store_db у RO-проєкцію CORPUS CRM."""
    # 1. Збираємо знімок закупівель (PO) і переміщень (Transfers)
    shipments = crm_outbox_repo.load_backfill_supply_snapshot(limit=limit)

    # 2. Відправляємо пакетний backfill у CORPUS CRM
    result = crm_client.sync_supply_backfill(shipments)
    return {
        **result,
        "sent_shipments": len(shipments),
        "crm_public_url": settings.crm_public_url,
    }


def run_crm_outbox_sync(limit: int = 50) -> dict:
    """Вручну прогнати один батч Transactional Outbox Relay у CORPUS CRM."""
    stats = outbox_relay.relay_once(limit=limit)
    return {
        "ok": stats["failed"] == 0,
        **stats,
        "crm_public_url": settings.crm_public_url,
    }


def process_crm_webhook(
    raw_body: bytes,
    timestamp_header: str,
    signature_header: str,
) -> dict:
    """Перевірити Timestamp-HMAC вебхук від CORPUS CRM і підвищити VIP у store_db."""
    # 1. Верифікуємо криптографічний підпис та анти-replay вікно (±300 с)
    if not crm_client.verify_crm_webhook_signature(
        raw_body, timestamp_header, signature_header
    ):
        raise UnauthorizedError("Невалідний HMAC-підпис або timestamp від CORPUS CRM")

    # 2. Розбираємо JSON-пейлоад і обробляємо подію customer.vip_upgraded
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StoreError("Некоректний JSON у тілі CRM-вебхуку", 400) from exc

    event_type = str(payload.get("event_type") or "").strip()
    if event_type != "customer.vip_upgraded":
        return {"ok": True, "ignored": True, "event_type": event_type}

    raw_uid = payload.get("external_user_id")
    if not isinstance(raw_uid, int) or raw_uid <= 0:
        raise StoreError("У події customer.vip_upgraded некоректний external_user_id")

    # 3. Атомарно дедуплікуємо event_id у PostgreSQL та підвищуємо VIP-статус
    raw_event_id = str(payload.get("event_id") or "").strip()
    if not raw_event_id:
        digest = hashlib.sha256(
            timestamp_header.strip().encode("utf-8") + b"." + raw_body
        ).hexdigest()[:40]
        raw_event_id = f"crm-ts-{timestamp_header.strip()}-{digest}"

    result = crm_outbox_repo.apply_vip_upgrade_webhook(
        raw_uid,
        event_id=raw_event_id,
        source_service="corpus_crm",
    )

    logger.info(
        "Оброблено VIP-вебхук CORPUS CRM для user_id=%s (upgraded=%s, duplicate=%s)",
        raw_uid,
        result["upgraded"],
        result["duplicate"],
    )
    return {"ok": True, "event_type": event_type, **result}
