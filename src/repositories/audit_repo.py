"""Репозиторій аудиту дій персоналу (audit_logs) та історії статусів замовлень."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from core.request_context import get_current_client_ip, get_current_request_id
from db.connection import get_connection


def _json_default(value: Any) -> Any:
    """Безпечно серіалізувати Decimal, datetime і UUID для JSONB-колонок аудиту."""
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return str(value)


def _dump_json_or_none(state: dict[str, Any] | None) -> str | None:
    """Серіалізувати словник стану у JSON-рядок або повернути None для порожнього."""
    if state is None:
        return None
    return json.dumps(state, ensure_ascii=False, default=_json_default)


def record_order_status_change(
    cur: Any,
    *,
    order_id: int,
    old_status: str | None,
    new_status: str,
    changed_by_user_id: int | None = None,
    actor_role: str | None = None,
    reason: str | None = None,
) -> int:
    """Записати перехід статусу замовлення в order_status_history у поточній TX."""
    # 1. Формуємо лаконічну причину переходу в межах CHECK <= 500 символів
    clean_reason = (reason or "").strip()
    if not clean_reason and actor_role:
        clean_reason = f"Перехід статусу ({actor_role.strip()})"
    final_reason = clean_reason[:500] if clean_reason else None

    # 2. Вставляємо запис у таблицю order_status_history в межах відкритої транзакції
    cur.execute(
        """
        INSERT INTO order_status_history (
            order_id, from_status, to_status, changed_by_user_id, reason
        )
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (order_id, old_status, new_status, changed_by_user_id, final_reason),
    )
    return int(cur.fetchone()["id"])


def record_audit_log(
    cur: Any,
    *,
    actor_user_id: int | None = None,
    actor_role: str | None = None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    before_state: dict[str, Any] | None = None,
    after_state: dict[str, Any] | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> int:
    """Записати мутацію персоналу в audit_logs у межах поточної ACID-транзакції."""
    # 1. Нормалізуємо обов'язкові поля, контекст запиту та опційну роль актора
    clean_action = action.strip()[:80]
    clean_entity_type = entity_type.strip()[:80]
    clean_entity_id = (
        int(entity_id) if entity_id is not None and entity_id > 0 else None
    )
    resolved_ip = (ip_address or get_current_client_ip() or "").strip()[:64] or None
    resolved_req_id = (request_id or get_current_request_id() or "").strip()[
        :80
    ] or None

    enriched_after = dict(after_state) if after_state is not None else None
    if actor_role and enriched_after is not None and "actor_role" not in enriched_after:
        enriched_after["actor_role"] = actor_role

    # 2. Зберігаємо зріз стану до/після у JSONB-колонки audit_logs
    cur.execute(
        """
        INSERT INTO audit_logs (
            actor_user_id, action, entity_type, entity_id,
            old_values_json, new_values_json, ip_address, request_id
        )
        VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
        RETURNING id
        """,
        (
            actor_user_id,
            clean_action,
            clean_entity_type,
            clean_entity_id,
            _dump_json_or_none(before_state),
            _dump_json_or_none(enriched_after),
            resolved_ip,
            resolved_req_id,
        ),
    )
    return int(cur.fetchone()["id"])


def get_order_scope_meta(order_id: int) -> dict[str, Any] | None:
    """Отримати локацію виконання замовлення для перевірки RBAC-області менеджера."""
    # 1. Завантажуємо fulfillment_location_id та source_location_id замовлення
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.id,
                   o.fulfillment_location_id,
                   s.source_location_id
            FROM orders o
            LEFT JOIN shipments s ON s.order_id = o.id
            WHERE o.id = %s
            """,
            (order_id,),
        )
        return cur.fetchone()


def list_order_status_history(order_id: int) -> list[dict[str, Any]]:
    """Повернути хронологічну історію змін статусів замовлення з даними автора."""
    # 1. Вибираємо переходи order_status_history у порядку створення з LEFT JOIN users
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT h.id,
                   h.order_id,
                   h.from_status,
                   h.to_status,
                   h.changed_by_user_id,
                   u.email AS changed_by_email,
                   u.full_name AS changed_by_name,
                   u.role AS changed_by_role,
                   h.reason,
                   h.created_at
            FROM order_status_history h
            LEFT JOIN users u ON u.id = h.changed_by_user_id
            WHERE h.order_id = %s
            ORDER BY h.created_at ASC, h.id ASC
            """,
            (order_id,),
        )
        return [
            {
                "id": int(row["id"]),
                "order_id": int(row["order_id"]),
                "from_status": row["from_status"],
                "to_status": row["to_status"],
                "changed_by_user_id": row["changed_by_user_id"],
                "changed_by_email": row["changed_by_email"],
                "changed_by_name": row["changed_by_name"],
                "changed_by_role": row["changed_by_role"],
                "reason": row["reason"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in cur.fetchall()
        ]


def list_audit_logs(
    *,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Повернути відфільтрований журнал аудиту дій персоналу (від найсвіжіших)."""
    # 1. Нормалізуємо фільтри та межі пагінації без динамічного склеювання SQL
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    clean_entity = entity_type.strip() if entity_type and entity_type.strip() else None
    clean_action = action.strip() if action and action.strip() else None

    # 2. Завантажуємо записи audit_logs із профілем актора (email, ПІБ, роль)
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT al.id,
                   al.actor_user_id,
                   u.email AS actor_email,
                   u.full_name AS actor_name,
                   u.role AS actor_role,
                   al.action,
                   al.entity_type,
                   al.entity_id,
                   al.old_values_json,
                   al.new_values_json,
                   al.ip_address,
                   al.request_id,
                   al.created_at
            FROM audit_logs al
            LEFT JOIN users u ON u.id = al.actor_user_id
            WHERE (%s::text IS NULL OR al.entity_type = %s)
              AND (%s::text IS NULL OR al.action = %s)
            ORDER BY al.created_at DESC, al.id DESC
            LIMIT %s OFFSET %s
            """,
            (
                clean_entity,
                clean_entity,
                clean_action,
                clean_action,
                safe_limit,
                safe_offset,
            ),
        )
        return [
            {
                "id": int(row["id"]),
                "actor_user_id": row["actor_user_id"],
                "actor_email": row["actor_email"],
                "actor_name": row["actor_name"],
                "actor_role": row["actor_role"],
                "action": row["action"],
                "entity_type": row["entity_type"],
                "entity_id": row["entity_id"],
                "old_values": row["old_values_json"],
                "new_values": row["new_values_json"],
                "ip_address": row["ip_address"],
                "request_id": row["request_id"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in cur.fetchall()
        ]


def count_audit_logs(
    *,
    entity_type: str | None = None,
    action: str | None = None,
) -> int:
    """Порахувати загальну кількість записів audit_logs за поточними фільтрами."""
    # 1. Виконуємо параметризований COUNT(*) за опційними фільтрами
    clean_entity = entity_type.strip() if entity_type and entity_type.strip() else None
    clean_action = action.strip() if action and action.strip() else None
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM audit_logs
            WHERE (%s::text IS NULL OR entity_type = %s)
              AND (%s::text IS NULL OR action = %s)
            """,
            (clean_entity, clean_entity, clean_action, clean_action),
        )
        return int(cur.fetchone()["cnt"])
