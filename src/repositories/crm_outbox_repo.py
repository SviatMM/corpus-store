"""Репозиторій інтеграції з CORPUS CRM: Outbox Relay, Backfill, IDOR і VIP."""

import threading
import time
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from core.exceptions import NotFoundError
from db.connection import get_connection

# Суворий білий список подій для CRM Outbox Relay.
# Події payment.refund_retry_required та payment.late_webhook_refund_needed
# СВІДОМО ВИКЛЮЧЕНІ, щоб не чіпати чергу ручних ретраїв Звірки з банком!
CRM_RELAY_EVENT_TYPES: tuple[str, ...] = (
    "order.created",
    "order.pos_created",
    "order.status_updated",
    "order.cancelled",
    "order.refunded",
    "order.expired",
    "payment.succeeded",
    "payment.failed",
    "receipt.issued",
    "collection.published",
    "supply.created",
    "supply.status_updated",
    "supply.received",
    "stock.transfer_created",
    "stock.transfer_updated",
    "stock.transferred",
)

_TWO_DP = Decimal("0.01")
_FALLBACK_WEBHOOK_LOCK = threading.Lock()
_FALLBACK_WEBHOOK_EVENTS: dict[str, float] = {}
_FALLBACK_WEBHOOK_TTL_SECONDS = 600.0
_FALLBACK_WEBHOOK_MAX = 10_000


def _batch_enrich_outbox_events(cur, rows: list[dict]) -> list[dict]:
    """Пакетно збагатити сирі рядки outbox_events даними клієнта, замовлення й SKU."""
    # 1. Збираємо унікальні order_id та SKU з усіх подій батчу (без N+1)
    order_ids: set[int] = set()
    skus: set[str] = set()
    for row in rows:
        payload = row.get("payload_json") or {}
        if isinstance(payload, dict):
            raw_oid = payload.get("order_id")
            if raw_oid is None and row["aggregate_type"] == "order":
                raw_oid = row["aggregate_id"]
            if raw_oid is not None:
                order_ids.add(int(raw_oid))
            raw_sku = payload.get("sku")
            if raw_sku:
                skus.add(str(raw_sku).strip().upper())

    orders_map: dict[int, dict] = {}
    items_by_order: dict[int, list[dict]] = {}
    if order_ids:
        cur.execute(
            """
            SELECT o.id AS order_id, o.status, o.total, o.channel, o.created_at,
                   s.tracking_number,
                   u.id AS user_id, u.email, u.full_name, u.phone, u.customer_tier,
                   COALESCE(
                       (
                           SELECT p.status
                           FROM payments p
                           WHERE p.order_id = o.id
                           ORDER BY p.id DESC
                           LIMIT 1
                       ),
                       'pending'
                   ) AS payment_status
            FROM orders o
            JOIN users u ON u.id = o.user_id
            LEFT JOIN shipments s ON s.order_id = o.id
            WHERE o.id = ANY(%s)
            """,
            (list(order_ids),),
        )
        for r in cur.fetchall():
            orders_map[int(r["order_id"])] = r

        cur.execute(
            """
            SELECT oi.order_id, pv.sku, p.name AS product_name,
                   pv.size, pv.color, oi.quantity, oi.unit_price
            FROM order_items oi
            JOIN product_variants pv ON pv.id = oi.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE oi.order_id = ANY(%s)
            ORDER BY oi.order_id ASC, oi.id ASC
            """,
            (list(order_ids),),
        )
        for item_row in cur.fetchall():
            oid_key = int(item_row["order_id"])
            items_by_order.setdefault(oid_key, []).append(
                {
                    "sku": item_row["sku"],
                    "product_name": item_row["product_name"],
                    "size": item_row["size"],
                    "color": item_row["color"],
                    "quantity": int(item_row["quantity"]),
                    "unit_price": str(
                        Decimal(str(item_row["unit_price"])).quantize(
                            _TWO_DP, rounding=ROUND_HALF_UP
                        )
                    ),
                }
            )

    skus_map: dict[str, dict] = {}
    if skus:
        cur.execute(
            """
            SELECT pv.id AS variant_id, pv.sku, pv.size, pv.color,
                   p.id AS product_id, p.name AS product_name
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE UPPER(pv.sku) = ANY(%s)
            """,
            (list(skus),),
        )
        for r in cur.fetchall():
            skus_map[str(r["sku"]).strip().upper()] = r

    # 2. Будуємо самодостатні конверти подій для передачі у CORPUS CRM
    enriched: list[dict] = []
    for row in rows:
        payload = row.get("payload_json") or {}
        oid = payload.get("order_id") if isinstance(payload, dict) else None
        if oid is None and row["aggregate_type"] == "order":
            oid = row["aggregate_id"]
        order_info = orders_map.get(int(oid)) if oid is not None else None

        sku_raw = payload.get("sku") if isinstance(payload, dict) else None
        variant_info = skus_map.get(str(sku_raw).strip().upper()) if sku_raw else None

        envelope: dict = {
            "event_id": str(row["id"]),
            "event_type": row["event_type"],
            "source_service": "corpus_terrae",
            "created_at": row["created_at"].isoformat(),
            "payload": payload if isinstance(payload, dict) else {},
        }
        if order_info is not None:
            envelope["customer"] = {
                "external_user_id": int(order_info["user_id"]),
                "email": order_info["email"],
                "full_name": order_info["full_name"],
                "phone": order_info["phone"],
                "tier": order_info["customer_tier"],
            }
            envelope["order"] = {
                "order_id": int(order_info["order_id"]),
                "status": order_info["status"],
                "payment_status": order_info["payment_status"],
                "total": str(
                    Decimal(str(order_info["total"])).quantize(
                        _TWO_DP, rounding=ROUND_HALF_UP
                    )
                ),
                "channel": order_info["channel"],
                "tracking_number": order_info["tracking_number"],
                "items_summary": items_by_order.get(int(order_info["order_id"]), []),
                "ordered_at": (
                    order_info["created_at"].isoformat()
                    if order_info.get("created_at") is not None
                    else None
                ),
            }
        if variant_info is not None:
            envelope["variant"] = {
                "variant_id": int(variant_info["variant_id"]),
                "sku": variant_info["sku"],
                "product_id": int(variant_info["product_id"]),
                "product_name": variant_info["product_name"],
                "size": variant_info["size"],
                "color": variant_info["color"],
            }
        enriched.append(envelope)

    return enriched


def relay_pending_crm_events(
    dispatch_fn: Callable[[dict], dict],
    *,
    limit: int = 50,
    max_attempts: int = 5,
    lease_seconds: int = 60,
) -> dict:
    """Доставити pending-події CRM у двох коротких TX (НУЛЬ HTTP під локом БД)."""
    envelopes: list[dict] = []
    claimed_ids: list[str] = []

    # 1. Коротка TX #1: захоплюємо готові до відправки події, збагачуємо й ставимо lease
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, aggregate_type, aggregate_id, event_type,
                   payload_json, created_at
            FROM outbox_events
            WHERE status = 'pending'
              AND (next_retry_at IS NULL OR next_retry_at <= NOW())
              AND event_type = ANY(%s)
            ORDER BY created_at ASC, id ASC
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (list(CRM_RELAY_EVENT_TYPES), limit),
        )
        rows = cur.fetchall()
        if not rows:
            return {
                "claimed": 0,
                "published": 0,
                "failed": 0,
                "dead_lettered": 0,
                "last_error": None,
            }

        claimed_ids = [str(row["id"]) for row in rows]
        envelopes = _batch_enrich_outbox_events(cur, rows)
        cur.execute(
            """
            UPDATE outbox_events
            SET next_retry_at = NOW() + make_interval(secs => %s)
            WHERE id = ANY(%s::uuid[])
            """,
            (lease_seconds, claimed_ids),
        )

    # 2. Поза будь-якою транзакцією БД: доставляємо кожну подію незалежно (без break)
    delivered_ids: list[str] = []
    failed_items: list[tuple[str, str]] = []
    last_error: str | None = None
    for envelope in envelopes:
        try:
            dispatch_fn(envelope)
            delivered_ids.append(envelope["event_id"])
        except Exception as exc:  # noqa: BLE001
            err_msg = (str(exc).strip() or type(exc).__name__)[:500]
            failed_items.append((envelope["event_id"], err_msg))
            last_error = err_msg

    # 3. Коротка TX #2: фіксуємо published або інкрементуємо attempts + backoff / DLQ
    dead_lettered = 0
    safe_max_attempts = max(1, min(int(max_attempts), 20))
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        if delivered_ids:
            cur.execute(
                """
                UPDATE outbox_events
                SET status = 'published',
                    published_at = NOW(),
                    last_error = NULL,
                    next_retry_at = NULL
                WHERE id = ANY(%s::uuid[])
                """,
                (delivered_ids,),
            )

        for event_id, err_msg in failed_items:
            cur.execute(
                """
                UPDATE outbox_events
                SET attempts = LEAST(20, attempts + 1),
                    last_error = %s,
                    status = CASE
                        WHEN attempts + 1 >= %s THEN 'failed'
                        ELSE 'pending'
                    END,
                    next_retry_at = CASE
                        WHEN attempts + 1 >= %s THEN NULL
                        ELSE NOW() + make_interval(
                            secs => LEAST(300, 5 * POWER(2, LEAST(attempts, 6))::int)
                        )
                    END
                WHERE id = %s::uuid
                  AND status = 'pending'
                RETURNING status
                """,
                (err_msg, safe_max_attempts, safe_max_attempts, event_id),
            )
            updated = cur.fetchone()
            if updated is not None and updated["status"] == "failed":
                dead_lettered += 1

    return {
        "claimed": len(claimed_ids),
        "published": len(delivered_ids),
        "failed": len(failed_items),
        "dead_lettered": dead_lettered,
        "last_error": last_error,
    }


def load_backfill_customers_snapshot() -> list[dict]:
    """Завантажити знімок усіх покупців і їхній оплачений LTV (Decimal) для CRM."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Агрегуємо оплачений LTV (payments.status = 'succeeded') по клієнтах
        cur.execute(
            """
            WITH order_payment_flags AS (
                SELECT o.id AS order_id,
                       o.user_id,
                       o.total,
                       o.status,
                       o.created_at,
                       EXISTS (
                           SELECT 1
                           FROM payments p
                           WHERE p.order_id = o.id AND p.status = 'succeeded'
                       ) AS is_paid
                FROM orders o
            )
            SELECT u.id AS external_user_id,
                   u.email,
                   u.full_name,
                   u.phone,
                   u.customer_tier AS tier,
                   COUNT(opf.order_id) AS orders_count,
                   COUNT(opf.order_id) FILTER (
                       WHERE opf.is_paid AND opf.status <> 'refunded'
                   ) AS paid_orders_count,
                   COALESCE(
                       SUM(opf.total) FILTER (
                           WHERE opf.is_paid AND opf.status <> 'refunded'
                       ),
                       0
                   ) AS lifetime_value,
                   MAX(opf.created_at) AS last_order_at
            FROM users u
            LEFT JOIN order_payment_flags opf ON opf.user_id = u.id
            WHERE u.role = 'customer'
            GROUP BY u.id
            ORDER BY u.id ASC
            """
        )
        return [
            {
                "external_user_id": int(r["external_user_id"]),
                "email": r["email"],
                "full_name": r["full_name"],
                "phone": r["phone"],
                "tier": r["tier"],
                "orders_count": int(r["orders_count"]),
                "paid_orders_count": int(r["paid_orders_count"]),
                "lifetime_value": str(
                    Decimal(str(r["lifetime_value"])).quantize(
                        _TWO_DP, rounding=ROUND_HALF_UP
                    )
                ),
                "last_order_at": (
                    r["last_order_at"].isoformat() if r["last_order_at"] else None
                ),
            }
            for r in cur.fetchall()
        ]


def load_backfill_orders_snapshot(limit: int = 500) -> list[dict]:
    """Завантажити знімок історичних замовлень для RO-проєкції crm_orders у CRM."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Вибираємо замовлення з даними клієнта, останнього платежу та доставки
        cur.execute(
            """
            SELECT o.id AS external_order_id,
                   o.user_id AS external_user_id,
                   u.email AS customer_email,
                   u.full_name AS customer_name,
                   o.status,
                   o.channel,
                   o.total,
                   o.created_at AS ordered_at,
                   s.tracking_number,
                   COALESCE(
                       (
                           SELECT p.status
                           FROM payments p
                           WHERE p.order_id = o.id
                           ORDER BY p.id DESC
                           LIMIT 1
                       ),
                       'pending'
                   ) AS payment_status
            FROM orders o
            JOIN users u ON u.id = o.user_id
            LEFT JOIN shipments s ON s.order_id = o.id
            ORDER BY o.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        orders_rows = cur.fetchall()
        if not orders_rows:
            return []

        # 2. Пакетно підвантажуємо позиції order_items без N+1 запитів
        order_ids = [int(r["external_order_id"]) for r in orders_rows]
        cur.execute(
            """
            SELECT oi.order_id, pv.sku, p.name AS product_name,
                   pv.size, pv.color, oi.quantity, oi.unit_price
            FROM order_items oi
            JOIN product_variants pv ON pv.id = oi.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE oi.order_id = ANY(%s)
            ORDER BY oi.order_id ASC, oi.id ASC
            """,
            (order_ids,),
        )
        items_by_order: dict[int, list[dict]] = {}
        for item_row in cur.fetchall():
            oid = int(item_row["order_id"])
            items_by_order.setdefault(oid, []).append(
                {
                    "sku": item_row["sku"],
                    "product_name": item_row["product_name"],
                    "size": item_row["size"],
                    "color": item_row["color"],
                    "quantity": int(item_row["quantity"]),
                    "unit_price": str(
                        Decimal(str(item_row["unit_price"])).quantize(
                            _TWO_DP, rounding=ROUND_HALF_UP
                        )
                    ),
                }
            )

        # 3. Формуємо точний контракт BackfillOrderItem для POST /api/v1/sync/orders
        return [
            {
                "external_order_id": int(r["external_order_id"]),
                "external_user_id": (
                    int(r["external_user_id"])
                    if r["external_user_id"] is not None
                    else None
                ),
                "customer_email": str(r["customer_email"] or ""),
                "customer_name": r["customer_name"],
                "status": str(r["status"]),
                "payment_status": str(r["payment_status"] or "pending"),
                "channel": str(r["channel"] or "web"),
                "total": str(
                    Decimal(str(r["total"])).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                ),
                "tracking_number": r["tracking_number"],
                "items_summary": items_by_order.get(int(r["external_order_id"]), []),
                "ordered_at": (
                    r["ordered_at"].isoformat() if r["ordered_at"] is not None else None
                ),
            }
            for r in orders_rows
        ]


def load_backfill_supply_snapshot(limit: int = 500) -> list[dict]:
    """Завантажити знімок поставок (PO) та погрузок (Transfers) для CRM."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо закупівлі від фабрик (purchase_orders)
        cur.execute(
            """
            SELECT po.id AS external_id,
                   po.status,
                   po.total_cost_usd,
                   po.currency,
                   po.ordered_at,
                   po.expected_arrival_at,
                   po.received_at,
                   po.notes,
                   s.name AS origin_name,
                   s.country AS origin_country,
                   l.name AS destination_name,
                   l.city AS destination_city,
                   COALESCE(u.full_name, '') AS created_by_name
            FROM purchase_orders po
            JOIN suppliers s ON s.id = po.supplier_id
            JOIN locations l ON l.id = po.destination_location_id
            LEFT JOIN users u ON u.id = po.created_by_user_id
            ORDER BY po.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        po_rows = cur.fetchall()
        items_by_po: dict[int, list[dict]] = {}
        if po_rows:
            po_ids = [int(r["external_id"]) for r in po_rows]
            cur.execute(
                """
                SELECT poi.purchase_order_id, pv.sku, p.name AS product_name,
                       pv.size, pv.color, poi.quantity_ordered, poi.unit_cost_usd
                FROM purchase_order_items poi
                JOIN product_variants pv ON pv.id = poi.variant_id
                JOIN products p ON p.id = pv.product_id
                WHERE poi.purchase_order_id = ANY(%s)
                ORDER BY poi.purchase_order_id ASC, poi.id ASC
                """,
                (po_ids,),
            )
            for item_row in cur.fetchall():
                pid = int(item_row["purchase_order_id"])
                items_by_po.setdefault(pid, []).append(
                    {
                        "sku": item_row["sku"],
                        "product_name": item_row["product_name"],
                        "size": item_row["size"],
                        "color": item_row["color"],
                        "quantity": int(item_row["quantity_ordered"]),
                        "unit_cost_usd": str(
                            Decimal(str(item_row["unit_cost_usd"])).quantize(
                                _TWO_DP, rounding=ROUND_HALF_UP
                            )
                        ),
                    }
                )

        # 2. Завантажуємо внутрішні погрузки Склад -> Магазини (Header + Line Items)
        cur.execute(
            """
            SELECT st.id AS external_id,
                   st.status,
                   st.quantity,
                   st.created_at AS ordered_at,
                   st.expected_arrival_at,
                   st.received_at,
                   st.notes,
                   lf.name AS origin_name,
                   lf.city AS origin_country,
                   lt.name AS destination_name,
                   lt.city AS destination_city,
                   pv.sku,
                   p.name AS product_name,
                   pv.size,
                   pv.color,
                   COALESCE(u.full_name, '') AS created_by_name
            FROM stock_transfers st
            JOIN locations lf ON lf.id = st.from_location_id
            JOIN locations lt ON lt.id = st.to_location_id
            LEFT JOIN product_variants pv ON pv.id = st.variant_id
            LEFT JOIN products p ON p.id = pv.product_id
            LEFT JOIN users u ON u.id = st.created_by_user_id
            ORDER BY st.id DESC
            LIMIT %s
            """,
            (limit,),
        )
        tr_rows = cur.fetchall()
        items_by_tr: dict[int, list[dict]] = {}
        if tr_rows:
            tr_ids = [int(r["external_id"]) for r in tr_rows]
            cur.execute(
                """
                SELECT sti.transfer_id, pv.sku, p.name AS product_name,
                       pv.size, pv.color, sti.quantity
                FROM stock_transfer_items sti
                JOIN product_variants pv ON pv.id = sti.variant_id
                JOIN products p ON p.id = pv.product_id
                WHERE sti.transfer_id = ANY(%s)
                ORDER BY sti.transfer_id ASC, sti.id ASC
                """,
                (tr_ids,),
            )
            for item_row in cur.fetchall():
                tid = int(item_row["transfer_id"])
                items_by_tr.setdefault(tid, []).append(
                    {
                        "sku": item_row["sku"],
                        "product_name": item_row["product_name"],
                        "size": item_row["size"],
                        "color": item_row["color"],
                        "quantity": int(item_row["quantity"]),
                        "unit_cost_usd": None,
                    }
                )

        # 3. Об'єднуємо обидва потоки у єдиний контракт SupplyShipmentItem
        shipments: list[dict] = []
        for r in po_rows:
            po_id = int(r["external_id"])
            po_items = items_by_po.get(po_id, [])
            shipments.append(
                {
                    "shipment_kind": "purchase_order",
                    "external_id": po_id,
                    "reference_code": f"PO-{po_id:04d}",
                    "status": str(r["status"]),
                    "origin_name": str(r["origin_name"]),
                    "origin_country": str(r["origin_country"] or ""),
                    "destination_name": str(r["destination_name"]),
                    "destination_city": str(r["destination_city"] or ""),
                    "total_units": sum(int(i["quantity"]) for i in po_items),
                    "total_cost_usd": str(
                        Decimal(str(r["total_cost_usd"])).quantize(
                            _TWO_DP, rounding=ROUND_HALF_UP
                        )
                    ),
                    "currency": str(r["currency"] or "USD"),
                    "notes": str(r["notes"] or ""),
                    "created_by_name": str(r["created_by_name"] or ""),
                    "items_summary": po_items,
                    "ordered_at": (
                        r["ordered_at"].isoformat() if r["ordered_at"] else None
                    ),
                    "expected_arrival_at": (
                        r["expected_arrival_at"].isoformat()
                        if r["expected_arrival_at"]
                        else None
                    ),
                    "received_at": (
                        r["received_at"].isoformat() if r["received_at"] else None
                    ),
                }
            )

        for r in tr_rows:
            tr_id = int(r["external_id"])
            tr_items = items_by_tr.get(tr_id)
            if not tr_items and r.get("sku"):
                tr_items = [
                    {
                        "sku": r["sku"],
                        "product_name": r["product_name"],
                        "size": r["size"],
                        "color": r["color"],
                        "quantity": int(r["quantity"]),
                        "unit_cost_usd": None,
                    }
                ]
            tr_items = tr_items or []
            total_units = (
                sum(int(i["quantity"]) for i in tr_items)
                if tr_items
                else int(r["quantity"])
            )
            shipments.append(
                {
                    "shipment_kind": "stock_transfer",
                    "external_id": tr_id,
                    "reference_code": f"TR-{tr_id:04d}",
                    "status": str(r["status"]),
                    "origin_name": str(r["origin_name"]),
                    "origin_country": str(r["origin_country"] or ""),
                    "destination_name": str(r["destination_name"]),
                    "destination_city": str(r["destination_city"] or ""),
                    "total_units": total_units,
                    "total_cost_usd": "0.00",
                    "currency": "UAH",
                    "notes": str(r["notes"] or ""),
                    "created_by_name": str(r["created_by_name"] or ""),
                    "items_summary": tr_items,
                    "ordered_at": (
                        r["ordered_at"].isoformat() if r["ordered_at"] else None
                    ),
                    "expected_arrival_at": (
                        r["expected_arrival_at"].isoformat()
                        if r["expected_arrival_at"]
                        else None
                    ),
                    "received_at": (
                        r["received_at"].isoformat() if r["received_at"] else None
                    ),
                }
            )

        return shipments


def get_published_variant_meta(variant_id: int) -> dict | None:
    """Отримати метадані опублікованого SKU та його загальний вільний залишок."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT pv.id AS variant_id,
                   pv.sku,
                   pv.size,
                   pv.color,
                   p.id AS product_id,
                   p.name AS product_name,
                   COALESCE(SUM(GREATEST(0, inv.stock_qty - inv.reserved_qty)), 0)
                       AS available_qty
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            LEFT JOIN inventory inv ON inv.variant_id = pv.id
            LEFT JOIN locations l ON l.id = inv.location_id AND l.is_active = TRUE
            WHERE pv.id = %s
              AND pv.is_active = TRUE
              AND p.status = 'published'
              AND p.is_active = TRUE
            GROUP BY pv.id, p.id
            """,
            (variant_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return {
            "variant_id": int(row["variant_id"]),
            "sku": row["sku"],
            "size": row["size"],
            "color": row["color"],
            "product_id": int(row["product_id"]),
            "product_name": row["product_name"],
            "available_qty": int(row["available_qty"]),
        }


def verify_order_belongs_to_user(user_id: int, order_id: int) -> bool:
    """Перевірити, що замовлення належить поточному покупцю (захист від IDOR)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM orders WHERE id = %s AND user_id = %s",
            (order_id, user_id),
        )
        return cur.fetchone() is not None


def upgrade_user_to_vip(user_id: int) -> dict | None:
    """Ідемпотентно підвищити customer_tier користувача до vip у store_db."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, email, customer_tier
            FROM users
            WHERE id = %s
            FOR UPDATE
            """,
            (user_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None

        was_vip = row["customer_tier"] == "vip"
        if not was_vip:
            cur.execute(
                "UPDATE users SET customer_tier = 'vip' WHERE id = %s",
                (user_id,),
            )
        return {
            "user_id": int(row["id"]),
            "email": row["email"],
            "customer_tier": "vip",
            "upgraded": not was_vip,
        }


def _claim_fallback_webhook_event(event_id: str) -> bool:
    """Резервна in-memory дедуплікація без таблиці webhook_processed_events."""
    now = time.monotonic()
    with _FALLBACK_WEBHOOK_LOCK:
        expired = [
            key
            for key, expires_at in _FALLBACK_WEBHOOK_EVENTS.items()
            if expires_at <= now
        ]
        for key in expired:
            _FALLBACK_WEBHOOK_EVENTS.pop(key, None)
        if event_id in _FALLBACK_WEBHOOK_EVENTS:
            return False
        if len(_FALLBACK_WEBHOOK_EVENTS) >= _FALLBACK_WEBHOOK_MAX:
            oldest = next(iter(_FALLBACK_WEBHOOK_EVENTS))
            _FALLBACK_WEBHOOK_EVENTS.pop(oldest, None)
        _FALLBACK_WEBHOOK_EVENTS[event_id] = now + _FALLBACK_WEBHOOK_TTL_SECONDS
        return True


def apply_vip_upgrade_webhook(
    user_id: int,
    *,
    event_id: str,
    source_service: str = "corpus_crm",
) -> dict:
    """Атомарно дедуплікувати event_id CRM-вебхука і підвищити VIP у store_db."""
    clean_event_id = event_id.strip()[:200]
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Атомарно реєструємо event_id у webhook_processed_events (ON CONFLICT)
            cur.execute(
                """
                INSERT INTO webhook_processed_events (event_id, source_service)
                VALUES (%s, %s)
                ON CONFLICT (event_id) DO NOTHING
                RETURNING event_id
                """,
                (clean_event_id, source_service),
            )
            if cur.fetchone() is None:
                cur.execute(
                    "SELECT id, email, customer_tier FROM users WHERE id = %s",
                    (user_id,),
                )
                existing = cur.fetchone()
                return {
                    "user_id": user_id,
                    "email": existing["email"] if existing else None,
                    "customer_tier": existing["customer_tier"] if existing else None,
                    "upgraded": False,
                    "duplicate": True,
                    "event_id": clean_event_id,
                }

            # 2. Підвищуємо customer_tier у тій самій транзакції (при 404 — відкат обох)
            cur.execute(
                """
                SELECT id, email, customer_tier
                FROM users
                WHERE id = %s
                FOR UPDATE
                """,
                (user_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise NotFoundError(f"Користувача #{user_id} не знайдено у store_db")

            was_vip = row["customer_tier"] == "vip"
            if not was_vip:
                cur.execute(
                    "UPDATE users SET customer_tier = 'vip' WHERE id = %s",
                    (user_id,),
                )
            return {
                "user_id": int(row["id"]),
                "email": row["email"],
                "customer_tier": "vip",
                "upgraded": not was_vip,
                "duplicate": False,
                "event_id": clean_event_id,
            }
    except psycopg.errors.UndefinedTable:
        # 3. Fallback для контейнерів із SKIP_STARTUP_DDL=1 до запуску міграції БД
        if not _claim_fallback_webhook_event(clean_event_id):
            return {
                "user_id": user_id,
                "email": None,
                "customer_tier": None,
                "upgraded": False,
                "duplicate": True,
                "event_id": clean_event_id,
            }
        upgraded = upgrade_user_to_vip(user_id)
        if upgraded is None:
            raise NotFoundError(
                f"Користувача #{user_id} не знайдено у store_db"
            ) from None
        return {**upgraded, "duplicate": False, "event_id": clean_event_id}
