"""Репозиторій живого моніторингу всіх 41 таблиці PostgreSQL і Outbox."""

from psycopg import sql

from db.connection import get_connection

ALL_TABLES = [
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
    "lookbook_subjects",
    "lookbook_subject_items",
    "media_templates",
    "media_assets",
    "media_asset_sources",
    "brand_models",
    "model_reference_assets",
    "model_looks",
    "model_look_items",
    "media_production_briefs",
    "inventory",
    "stock_transfers",
    "stock_transfer_items",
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
    "webhook_processed_events",
]
ALL_41_TABLES = ALL_TABLES
ALL_32_TABLES = ALL_TABLES
ALL_31_TABLES = ALL_TABLES
ALL_29_TABLES = ALL_TABLES
ALL_26_TABLES = ALL_TABLES
ALL_25_TABLES = ALL_TABLES


def get_database_stats() -> dict:
    """Порахувати рядки у всіх 41 фізичних таблицях й останні події outbox_events."""
    counts: dict[str, int] = {}
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Рахуємо кількість записів у кожній із 41 таблиці схеми (psycopg.sql)
        for table_name in ALL_TABLES:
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
        "total_tables": len(ALL_TABLES),
        "tables": counts,
        "recent_outbox": recent_outbox,
    }
