"""Репозиторій читання замовлень: історія покупця та перевірка для банківської сесії."""

from decimal import Decimal

from core.exceptions import ConflictError, NotFoundError
from db.connection import get_connection
from repositories.order_checkout_repo import release_expired_reservations
from repositories.order_common import _attach_order_relations, format_order_header


def get_order_for_bank_session(user_id: int, order_id: int) -> dict:
    """Перевірити власника і статус pending перед створенням інвойсу в CORPUS BANK."""
    # 1. Звільняємо прострочені резерви перед перевіркою статусу замовлення
    release_expired_reservations()

    # 2. Завантажуємо замовлення покупця разом з останнім платіжним наміром
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT o.id, o.status, o.total, o.reserved_until,
                   p.provider, p.provider_payment_id
            FROM orders o
            LEFT JOIN payments p ON p.order_id = o.id
            WHERE o.id = %s AND o.user_id = %s
            ORDER BY p.id DESC
            LIMIT 1
            """,
            (order_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFoundError(
                "Замовлення не знайдено або воно належить іншому покупцю"
            )
        if row["status"] != "pending":
            raise ConflictError(
                f"Оплата в банку неможлива: статус замовлення «{row['status']}»"
            )
        return {
            "id": row["id"],
            "total": Decimal(str(row["total"])),
            "provider": row["provider"],
            "provider_payment_id": row["provider_payment_id"],
        }


def load_user_orders(user_id: int, limit: int = 15) -> list[dict]:
    """Завантажити історію замовлень із ТТН, оплатою та ПРРО (без N+1)."""
    # 1. Звільняємо прострочені резерви перед відображенням історії
    release_expired_reservations()

    with get_connection() as conn, conn.cursor() as cur:
        # 2. Завантажуємо заголовки останніх замовлень покупця
        cur.execute(
            """
            SELECT o.id, o.status, o.channel, o.fulfillment_location_id,
                   o.manager_note, o.subtotal, o.discount_amount, o.delivery_cost,
                   o.total, o.idempotency_key, o.reserved_until, o.created_at,
                   pc.code AS promo_code
            FROM orders o
            LEFT JOIN promo_codes pc ON pc.id = o.promo_code_id
            WHERE o.user_id = %s
            ORDER BY o.id DESC
            LIMIT %s
            """,
            (user_id, limit),
        )
        rows = cur.fetchall()
        if not rows:
            return []

        orders = []
        orders_by_id: dict[int, dict] = {}
        for row in rows:
            formatted = format_order_header(row)
            formatted["promo_code"] = row["promo_code"]
            formatted["items"] = []
            formatted["shipment"] = None
            formatted["payment"] = None
            formatted["receipts"] = []
            orders.append(formatted)
            orders_by_id[formatted["id"]] = formatted

        # 3. Пакетно приєднуємо позиції, доставку, платежі та чеки ПРРО
        _attach_order_relations(cur, orders_by_id)
        return orders
