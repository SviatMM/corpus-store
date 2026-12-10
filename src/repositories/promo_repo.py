"""Репозиторій промокодів (promo_codes): список, пошук, ліміти та адмін-CRUD."""

import psycopg

from core.exceptions import ConflictError, NotFoundError
from db.connection import get_connection, money_float
from repositories.audit_repo import record_audit_log
from schemas.promo import PromoCreateRequest, PromoUpdateRequest


def format_promo_row(row: dict) -> dict:
    """Відформатувати рядок promo_codes у JSON-словник для клієнта й адмінки."""
    return {
        "id": row["id"],
        "code": row["code"],
        "discount_type": row["discount_type"],
        "discount_value": money_float(row["discount_value"]),
        "min_order_total": money_float(row["min_order_total"]),
        "valid_until": row["valid_until"].isoformat(),
        "is_active": bool(row["is_active"]),
        "max_uses": row["max_uses"],
        "used_count": int(row["used_count"]),
        "per_user_limit": row["per_user_limit"],
    }


def list_promos() -> list[dict]:
    """Повернути всі промокоди з активністю, термінами та лічильниками використань."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо всі промокоди (спочатку активні, потім найновіші)
        cur.execute(
            """
            SELECT id, code, discount_type, discount_value, min_order_total,
                   valid_until, is_active, max_uses, used_count, per_user_limit
            FROM promo_codes
            ORDER BY is_active DESC, id DESC
            """
        )
        return [format_promo_row(row) for row in cur.fetchall()]


def get_promo_by_code(code: str) -> dict | None:
    """Знайти сирий запис промокоду без урахування регістру (з Decimal і datetime)."""
    # 1. Нормалізуємо введений код перед пошуком
    clean_code = code.strip().upper()
    if not clean_code:
        return None

    # 2. Завантажуємо повний запис промокоду включно з лімітами використань
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, code, discount_type, discount_value, min_order_total,
                   valid_until, is_active, max_uses, used_count, per_user_limit
            FROM promo_codes
            WHERE UPPER(code) = UPPER(%s)
            """,
            (clean_code,),
        )
        return cur.fetchone()


def count_user_promo_uses(user_id: int, promo_id: int) -> int:
    """Порахувати кількість чинних (не скасованих/прострочених) застосувань юзером."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Рахуємо замовлення користувача з цим promo_code_id поза cancelled/expired
        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM orders
            WHERE user_id = %s
              AND promo_code_id = %s
              AND status NOT IN ('cancelled', 'expired')
            """,
            (user_id, promo_id),
        )
        return int(cur.fetchone()["cnt"])


def create_promo(
    req: PromoCreateRequest,
    *,
    actor: dict | None = None,
) -> dict:
    """Створити новий промокод у PostgreSQL (UniqueViolation -> ConflictError)."""
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Зберігаємо новий промокод з усіма лімітами та Decimal-значеннями
            cur.execute(
                """
                INSERT INTO promo_codes (
                    code, discount_type, discount_value, min_order_total,
                    valid_until, is_active, max_uses, used_count, per_user_limit
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s)
                RETURNING id, code, discount_type, discount_value, min_order_total,
                          valid_until, is_active, max_uses, used_count, per_user_limit
                """,
                (
                    req.code,
                    req.discount_type,
                    req.discount_value,
                    req.min_order_total,
                    req.valid_until,
                    req.is_active,
                    req.max_uses,
                    req.per_user_limit,
                ),
            )
            created = cur.fetchone()
            record_audit_log(
                cur,
                actor_user_id=actor["id"] if actor else None,
                actor_role=actor.get("role") if actor else None,
                action="promo.create",
                entity_type="promo_code",
                entity_id=created["id"],
                before_state=None,
                after_state={
                    "code": created["code"],
                    "discount_type": created["discount_type"],
                    "discount_value": created["discount_value"],
                    "min_order_total": created["min_order_total"],
                    "is_active": bool(created["is_active"]),
                    "max_uses": created["max_uses"],
                    "per_user_limit": created["per_user_limit"],
                },
            )
            return format_promo_row(created)
    except psycopg.errors.UniqueViolation as exc:
        raise ConflictError(f"Промокод «{req.code}» вже існує") from exc


def update_promo(
    promo_id: int,
    req: PromoUpdateRequest,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити параметри промокоду під блокуванням FOR UPDATE із перевіркою ліміту."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо рядок промокоду FOR UPDATE для безпечного порівняння used_count
        cur.execute(
            """
            SELECT id, code, discount_type, discount_value, min_order_total,
                   valid_until, is_active, max_uses, used_count, per_user_limit
            FROM promo_codes
            WHERE id = %s
            FOR UPDATE
            """,
            (promo_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Промокод не знайдено")

        # 2. Обчислюємо оновлені поля й перевіряємо інваріант max_uses >= used_count
        new_is_active = (
            req.is_active if req.is_active is not None else existing["is_active"]
        )
        new_min_total = (
            req.min_order_total
            if req.min_order_total is not None
            else existing["min_order_total"]
        )
        new_valid_until = (
            req.valid_until if req.valid_until is not None else existing["valid_until"]
        )
        new_max_uses = (
            req.max_uses if "max_uses" in req.model_fields_set else existing["max_uses"]
        )
        new_per_user_limit = (
            req.per_user_limit
            if "per_user_limit" in req.model_fields_set
            else existing["per_user_limit"]
        )

        used_count = int(existing["used_count"])
        if new_max_uses is not None and new_max_uses < used_count:
            raise ConflictError(
                f"Ліміт max_uses ({new_max_uses}) не може бути меншим за "
                f"вже використану кількість ({used_count})."
            )

        # 3. Зберігаємо оновлені параметри й повертаємо відформатований промокод
        cur.execute(
            """
            UPDATE promo_codes
            SET is_active = %s,
                min_order_total = %s,
                valid_until = %s,
                max_uses = %s,
                per_user_limit = %s
            WHERE id = %s
            RETURNING id, code, discount_type, discount_value, min_order_total,
                      valid_until, is_active, max_uses, used_count, per_user_limit
            """,
            (
                new_is_active,
                new_min_total,
                new_valid_until,
                new_max_uses,
                new_per_user_limit,
                promo_id,
            ),
        )
        updated = cur.fetchone()
        record_audit_log(
            cur,
            actor_user_id=actor["id"] if actor else None,
            actor_role=actor.get("role") if actor else None,
            action="promo.update",
            entity_type="promo_code",
            entity_id=promo_id,
            before_state={
                "is_active": bool(existing["is_active"]),
                "min_order_total": existing["min_order_total"],
                "valid_until": existing["valid_until"],
                "max_uses": existing["max_uses"],
                "per_user_limit": existing["per_user_limit"],
            },
            after_state={
                "is_active": bool(new_is_active),
                "min_order_total": new_min_total,
                "valid_until": new_valid_until,
                "max_uses": new_max_uses,
                "per_user_limit": new_per_user_limit,
            },
        )
        return format_promo_row(updated)
