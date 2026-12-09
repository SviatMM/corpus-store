"""Репозиторій живого моніторингу всіх 29 таблиць PostgreSQL і Outbox."""

from psycopg import sql

from db.connection import get_connection

ALL_29_TABLES = [
    "roles",
    "locations",
    "users",
    "refresh_tokens",
    "addresses",
    "audit_logs",
    "categories",
    "products",
    "product_variants",
    "product_images",
    "collections",
    "collection_products",
    "lookbooks",
    "lookbook_products",
    "inventory",
    "stock_transfers",
    "suppliers",
    "purchase_orders",
    "purchase_order_items",
    "cart_items",
    "wishlist_items",
    "promo_codes",
    "orders",
    "order_items",
    "order_status_history",
    "shipments",
    "payments",
    "fiscal_receipts",
    "outbox_events",
]
ALL_26_TABLES = ALL_29_TABLES
ALL_25_TABLES = ALL_29_TABLES


def get_database_stats() -> dict:
    """Порахувати рядки у всіх 29 фізичних таблицях і останні події outbox_events."""
    counts: dict[str, int] = {}
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Рахуємо кількість записів у кожній із 29 таблиць схеми (psycopg.sql)
        for table_name in ALL_29_TABLES:
            query = sql.SQL("SELECT COUNT(*) AS cnt FROM {}").format(
                sql.Identifier(table_name)
            )
            cur.execute(query)
            counts[table_name] = cur.fetchone()["cnt"]

        # 2. Завантажуємо 8 останніх подій із таблиці outbox_events
        cur.execute(
            """
            SELECT event_type, aggregate_type, aggregate_id, status, created_at
            FROM outbox_events
            ORDER BY created_at DESC
            LIMIT 8
            """
        )
        recent_outbox = [
            {
                "event_type": row["event_type"],
                "aggregate_type": row["aggregate_type"],
                "aggregate_id": row["aggregate_id"],
                "status": row["status"],
                "created_at": row["created_at"].isoformat(),
            }
            for row in cur.fetchall()
        ]

    # 3. Повертаємо повну зведену статистику бази даних
    return {
        "total_tables": len(ALL_29_TABLES),
        "tables": counts,
        "recent_outbox": recent_outbox,
    }
