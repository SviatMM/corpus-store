"""Сервіс ланцюга постачання (Китай/Бангладеш -> Склад -> 4 магазини) і БД-статів."""

from datetime import datetime
from decimal import Decimal

from core import config as app_config
from core.exceptions import ForbiddenError, StoreError
from db.seed import restock_demo_gear
from logic.supply import calculate_purchase_order_cost
from repositories import stats_repo, supply_repo


def get_supply_overview() -> dict:
    """Повернути постачальників, останні закупівлі й історію переміщень."""
    return supply_repo.list_supply_overview()


def accept_purchase_order(
    supplier_id: int,
    variant_id: int,
    quantity: int,
    unit_cost_usd: Decimal | float,
    *,
    status: str = "received",
    expected_arrival_at: datetime | None = None,
    notes: str = "",
    created_by_user_id: int | None = None,
    actor_role: str | None = None,
) -> dict:
    """Перевірити вартість партії та створити/оприбуткувати поставку на Склад."""
    # 1. Перевіряємо параметри закупівлі й рахуємо собівартість у USD
    try:
        calculate_purchase_order_cost(quantity, unit_cost_usd)
    except ValueError as err:
        raise StoreError(str(err)) from err

    # 2. Зберігаємо поставку в PostgreSQL і повертаємо оновлений огляд ланцюга
    result = supply_repo.receive_purchase_order(
        supplier_id,
        variant_id,
        quantity,
        unit_cost_usd,
        status=status,
        expected_arrival_at=expected_arrival_at,
        notes=notes,
        created_by_user_id=created_by_user_id,
        actor_role=actor_role,
    )
    return {
        "purchase_order": result,
        "supply": supply_repo.list_supply_overview(),
    }


def change_purchase_order_status(
    po_id: int,
    new_status: str,
    *,
    expected_arrival_at: datetime | None = None,
    notes: str | None = None,
    actor: dict | None = None,
) -> dict:
    """Оновити статус поставки від фабрики на Центральний склад."""
    actor_id = actor["id"] if actor else None
    actor_role = actor.get("role") if actor else None
    result = supply_repo.update_purchase_order_status(
        po_id,
        new_status,
        expected_arrival_at=expected_arrival_at,
        notes=notes,
        actor_user_id=actor_id,
        actor_role=actor_role,
    )
    return {
        "purchase_order": result,
        "supply": supply_repo.list_supply_overview(),
    }


def move_stock_to_store(
    to_location_id: int,
    variant_id: int,
    quantity: int,
    *,
    status: str = "received",
    expected_arrival_at: datetime | None = None,
    notes: str = "",
    actor: dict | None = None,
) -> dict:
    """Перемістити вільний залишок зі Складу у магазин із перевіркою RBAC-простору."""
    # 1. Якщо діє менеджер — дозволяємо переміщення лише у його власний простір
    if (
        actor is not None
        and actor.get("role") == "manager"
        and actor.get("location_id") != to_location_id
    ):
        raise ForbiddenError(
            "Менеджер може виконувати переміщення лише у свій закріплений простір"
        )

    # 2. Проводимо атомарне переміщення Склад -> Магазин
    actor_id = actor["id"] if actor else None
    actor_role = actor.get("role") if actor else None
    result = supply_repo.transfer_stock_to_store(
        to_location_id,
        variant_id,
        quantity,
        status=status,
        expected_arrival_at=expected_arrival_at,
        notes=notes,
        created_by_user_id=actor_id,
        actor_role=actor_role,
    )

    # 3. Повертаємо накладну переміщення і свіжий огляд постачання
    return {
        "transfer": result,
        "supply": supply_repo.list_supply_overview(),
    }


def change_stock_transfer_status(
    transfer_id: int,
    new_status: str,
    *,
    expected_arrival_at: datetime | None = None,
    notes: str | None = None,
    actor: dict | None = None,
) -> dict:
    """Оновити статус погрузки Склад -> Магазин."""
    actor_id = actor["id"] if actor else None
    actor_role = actor.get("role") if actor else None
    result = supply_repo.update_stock_transfer_status(
        transfer_id,
        new_status,
        expected_arrival_at=expected_arrival_at,
        notes=notes,
        actor_user_id=actor_id,
        actor_role=actor_role,
    )
    return {
        "transfer": result,
        "supply": supply_repo.list_supply_overview(),
    }


def get_db_stats() -> dict:
    """Повернути живий стан усіх 21 фізичних таблиць у PostgreSQL та Outbox."""
    return stats_repo.get_database_stats()


def reset_demo_inventory() -> dict:
    """Відновити стартові залишки по Складу й 4 фізичних магазинах."""
    # 1. Захищаємо продакшн-залишки від випадкового демо-скидання
    if app_config.settings.app_env == "production":
        raise ForbiddenError("Демо-ресток залишків заборонений у production-середовищі")

    # 2. Відновлюємо стартові залишки в dev-середовищі
    restock_demo_gear()
    return {"status": "ok"}
