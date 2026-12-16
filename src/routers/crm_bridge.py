"""HTTP-маршрути мосту CORPUS TERRAE ↔ CORPUS CRM (Back-in-Stock, підтримка, sync)."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from routers.deps import AdminUser, CurrentUser
from schemas.crm import (
    BackInStockSubscribeRequest,
    SupportTicketCreateRequest,
    SupportTicketMessageRequest,
)
from services import crm_bridge_service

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
