"""HTTP-маршрути ланцюга постачання, переміщень, БД-статистики та демо-рестоку."""

from typing import Annotated

from fastapi import APIRouter, Path

from core import config as app_config
from core.exceptions import ForbiddenError
from routers.deps import AdminUser, StaffUser
from schemas.supply import (
    PurchaseOrderRequest,
    PurchaseOrderStatusRequest,
    StockTransferRequest,
    StockTransferStatusRequest,
)
from services import supply_service

router = APIRouter(prefix="/api/v1", tags=["supply"])


@router.get("/supply")
def get_supply_route(_user: StaffUser) -> dict:
    """Повернути постачальників (Китай/Бангладеш), закупівлі й переміщення."""
    return supply_service.get_supply_overview()


@router.post("/supply/purchase-orders", status_code=201)
def receive_supply_route(body: PurchaseOrderRequest, user: AdminUser) -> dict:
    """Створити або прийняти партію товару від постачальника на Склад."""
    return supply_service.accept_purchase_order(
        body.supplier_id,
        body.variant_id,
        body.quantity,
        body.unit_cost_usd,
        status=body.status,
        expected_arrival_at=body.expected_arrival_at,
        notes=body.notes,
        created_by_user_id=user["id"],
        actor_role=user.get("role"),
    )


@router.patch("/supply/purchase-orders/{po_id}/status")
def update_po_status_route(
    po_id: Annotated[int, Path(gt=0)],
    body: PurchaseOrderStatusRequest,
    user: AdminUser,
) -> dict:
    """Змінити статус поставки від постачальника на Склад."""
    return supply_service.change_purchase_order_status(
        po_id,
        body.status,
        expected_arrival_at=body.expected_arrival_at,
        notes=body.notes,
        actor=user,
    )


@router.post("/supply/transfers", status_code=201)
def transfer_stock_route(body: StockTransferRequest, user: StaffUser) -> dict:
    """Перемістити товар із Центрального складу у фізичний магазин (із RBAC)."""
    return supply_service.move_stock_to_store(
        body.to_location_id,
        body.variant_id,
        body.quantity,
        status=body.status,
        expected_arrival_at=body.expected_arrival_at,
        notes=body.notes,
        actor=user,
    )


@router.patch("/supply/transfers/{transfer_id}/status")
def update_transfer_status_route(
    transfer_id: Annotated[int, Path(gt=0)],
    body: StockTransferStatusRequest,
    user: StaffUser,
) -> dict:
    """Змінити статус внутрішньої погрузки Склад -> Магазин."""
    return supply_service.change_stock_transfer_status(
        transfer_id,
        body.status,
        expected_arrival_at=body.expected_arrival_at,
        notes=body.notes,
        actor=user,
    )


@router.get("/db/stats")
def db_stats_route(_user: AdminUser) -> dict:
    """Повернути живий стан усіх 21 фізичних таблиць у PostgreSQL та Outbox."""
    return supply_service.get_db_stats()


@router.post("/demo/restock")
def restock_route(_user: AdminUser) -> dict:
    """Відновити стартові залишки по Центральному складу й 4 фізичних магазинах."""
    # 1. Блокуємо демо-ресток у production-середовищі (HTTP 403)
    if app_config.settings.app_env == "production":
        raise ForbiddenError("Демо-ресток залишків заборонений у production-середовищі")

    # 2. Відновлюємо стартові залишки в dev-оточенні
    return supply_service.reset_demo_inventory()
