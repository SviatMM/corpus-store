"""HTTP-маршрути мосту CORPUS TERRAE ↔ CORPUS CRM (Back-in-Stock, підтримка, sync)."""

import hmac
import os
from typing import Annotated

from fastapi import APIRouter, Header, Path, Query

from core import config as app_config
from core.exceptions import ForbiddenError, UnauthorizedError
from routers.deps import AdminUser, CurrentUser
from schemas.crm import (
    BackInStockSubscribeRequest,
    SupportTicketCreateRequest,
    SupportTicketMessageRequest,
)
from schemas.responses import OutboxDrainResponse
from services import crm_bridge_service, outbox_relay

router = APIRouter(prefix="/api/v1", tags=["crm"])


@router.get("/back-in-stock")
def list_back_in_stock_route(user: CurrentUser) -> dict:
    """Повернути підписки Back-in-Stock поточного покупця."""
    return crm_bridge_service.list_back_in_stock(user["id"])


@router.post("/back-in-stock", status_code=201)
def subscribe_back_in_stock_route(
    body: BackInStockSubscribeRequest,
    user: CurrentUser,
) -> dict:
    """Підписати поточного покупця на повідомлення про появу SKU."""
    return crm_bridge_service.subscribe_back_in_stock(user, body.variant_id)


@router.delete("/back-in-stock/{variant_id}")
def unsubscribe_back_in_stock_route(
    variant_id: Annotated[int, Path(gt=0)],
    user: CurrentUser,
) -> dict:
    """Скасувати підписку Back-in-Stock поточного покупця."""
    return crm_bridge_service.unsubscribe_back_in_stock(user["id"], variant_id)


@router.get("/support/tickets")
def list_support_tickets_route(user: CurrentUser) -> dict:
    """Повернути тікети підтримки поточного покупця з CORPUS CRM."""
    return crm_bridge_service.list_support_tickets(user["id"])


@router.post("/support/tickets", status_code=201)
def create_support_ticket_route(
    body: SupportTicketCreateRequest,
    user: CurrentUser,
) -> dict:
    """Створити нове звернення клієнта в підтримку CORPUS CRM."""
    return crm_bridge_service.create_support_ticket(user, body)


@router.post("/support/tickets/{ticket_id}/messages", status_code=201)
def reply_support_ticket_route(
    ticket_id: Annotated[int, Path(gt=0)],
    body: SupportTicketMessageRequest,
    user: CurrentUser,
) -> dict:
    """Додати повідомлення клієнта у його власний тікет підтримки."""
    return crm_bridge_service.reply_support_ticket(user, ticket_id, body.body)


@router.get("/support/notifications")
def list_support_notifications_route(user: CurrentUser) -> dict:
    """Повернути стрічку сповіщень поточного покупця з CORPUS CRM."""
    return crm_bridge_service.list_support_notifications(user["id"])


@router.post("/admin/crm/backfill")
def crm_backfill_route(_user: AdminUser) -> dict:
    """Синхронізувати всіх історичних клієнтів та LTV у CORPUS CRM (адмін)."""
    return crm_bridge_service.run_crm_backfill()


@router.post("/admin/crm/sync-orders")
def crm_sync_orders_route(
    _user: AdminUser,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> dict:
    """Синхронізувати історичні замовлення у Read-Only crm_orders CORPUS CRM."""
    return crm_bridge_service.run_crm_orders_sync(limit=limit)


@router.post("/admin/crm/sync-supply")
def crm_sync_supply_route(
    _user: AdminUser,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> dict:
    """Синхронізувати поставки та погрузки у Read-Only crm_supply_shipments CRM."""
    return crm_bridge_service.run_crm_supply_sync(limit=limit)


@router.post("/admin/crm/sync-outbox")
def crm_sync_outbox_route(
    _user: AdminUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    """Примусово прогнати батч Outbox Relay у CORPUS CRM (адмін)."""
    return crm_bridge_service.run_crm_outbox_sync(limit=limit)


def _verify_internal_drain_auth(
    authorization: str,
    x_corpus_crm_key: str,
) -> None:
    """Перевірити fail-closed авторизацію Vercel Cron (CRON_SECRET) або CRM-ключа."""
    # 1. Якщо не передано жодного заголовка авторизації — повертаємо 401
    auth_raw = authorization.strip()
    crm_key_raw = x_corpus_crm_key.strip()
    if not auth_raw and not crm_key_raw:
        raise UnauthorizedError(
            "Потрібен заголовок Authorization: Bearer <CRON_SECRET> "
            "або X-Corpus-Crm-Key"
        )

    # 2. Перевіряємо Bearer CRON_SECRET у constant-time, якщо змінну задано
    raw_cron_env = os.getenv("CRON_SECRET")
    expected_cron = (
        raw_cron_env.strip()
        if raw_cron_env is not None
        else app_config.settings.cron_secret.strip()
    )
    if expected_cron and auth_raw.lower().startswith("bearer "):
        provided_bearer = auth_raw[7:].strip()
        if provided_bearer and hmac.compare_digest(provided_bearer, expected_cron):
            return

    # 3. Перевіряємо внутрішній ключ сервісу X-Corpus-Crm-Key у constant-time
    expected_crm_key = app_config.settings.crm_service_key.strip()
    if (
        expected_crm_key
        and crm_key_raw
        and hmac.compare_digest(crm_key_raw, expected_crm_key)
    ):
        return

    # 4. Усі інші комбінації відхиляємо з 403 Forbidden (fail-closed)
    raise ForbiddenError("Невалідні облікові дані для внутрішнього дренажу Outbox")


@router.get(
    "/internal/outbox/drain",
    response_model=OutboxDrainResponse,
)
@router.post(
    "/internal/outbox/drain",
    response_model=OutboxDrainResponse,
)
def drain_outbox_route(
    authorization: Annotated[str, Header(alias="Authorization")] = "",
    x_corpus_crm_key: Annotated[str, Header(alias="X-Corpus-Crm-Key")] = "",
    crm_limit: Annotated[int, Query(ge=1, le=200)] = 50,
    refund_limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    """Виконати 1 батч CRM Outbox і 1 батч Bank Refund Retry (Vercel Cron / CRM)."""
    # 1. Проводимо сувору constant-time перевірку CRON_SECRET або X-Corpus-Crm-Key
    _verify_internal_drain_auth(authorization, x_corpus_crm_key)

    # 2. Запускаємо обмежений дренаж без прокидання 500 при транзитних збоях
    return outbox_relay.drain_once(
        crm_limit=crm_limit,
        refund_limit=refund_limit,
    )
