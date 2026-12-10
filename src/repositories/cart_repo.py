"""Репозиторій кошика покупця (cart_items) і промокодів (promo_codes)."""

from decimal import Decimal

from db.connection import get_connection, money_float


def load_user_cart(
    user_id: int,
    fulfillment_type: str = "delivery",
    pickup_location_id: int | None = None,
) -> list[dict]:
    """Завантажити кошик із залишком на складі або в обраному просторі."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Визначаємо цільову локацію перевірки залишків (склад або магазин)
        target_loc_id: int | None
        if fulfillment_type == "pickup" and pickup_location_id:
            target_loc_id = pickup_location_id
        else:
            cur.execute(
                """
                SELECT id FROM locations
                WHERE location_type = 'warehouse' AND is_active = TRUE
                ORDER BY id LIMIT 1
                """
            )
            row_wh = cur.fetchone()
            target_loc_id = int(row_wh["id"]) if row_wh else None

        # 2. Завантажуємо позиції кошика разом із SKU, фото й залишком локації
        cur.execute(
            """
            SELECT pv.id AS variant_id, p.id AS product_id, p.slug AS product_slug,
                   pv.sku, p.name, p.name AS product_name, p.brand,
                   pv.size, pv.color, pv.weight_grams, pv.price,
                   COALESCE(inv.stock_qty, 0) AS stock_qty,
                   COALESCE(inv.reserved_qty, 0) AS reserved_qty,
                   img.url AS primary_image,
                   c.quantity
            FROM cart_items c
            JOIN product_variants pv ON pv.id = c.variant_id
            JOIN products p ON p.id = pv.product_id
            LEFT JOIN inventory inv
                ON inv.variant_id = pv.id AND inv.location_id = %s
            LEFT JOIN LATERAL (
                SELECT pi.url
                FROM product_images pi
                WHERE pi.product_id = p.id
                ORDER BY pi.is_primary DESC, pi.sort_order, pi.id
                LIMIT 1
            ) img ON TRUE
            WHERE c.user_id = %s
              AND pv.is_active = TRUE
              AND p.is_active = TRUE
              AND p.status = 'published'
            ORDER BY c.id
            """,
            (target_loc_id, user_id),
        )
        rows = cur.fetchall()

        # 3. Рахуємо доступний залишок, unit_price і line_total для фронтенду
        for row in rows:
            unit_dec = Decimal(str(row["price"]))
            line_dec = (unit_dec * int(row["quantity"])).quantize(Decimal("0.01"))
            row["price"] = money_float(unit_dec)
            row["unit_price"] = money_float(unit_dec)
            row["line_total"] = money_float(line_dec)
            row["available_qty"] = max(0, row["stock_qty"] - row["reserved_qty"])
        return rows


def get_cart_item_quantity(user_id: int, variant_id: int) -> int:
    """Отримати поточну кількість опублікованого SKU в кошику покупця (0 якщо немає)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.quantity
            FROM cart_items c
            JOIN product_variants pv ON pv.id = c.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE c.user_id = %s AND c.variant_id = %s
              AND pv.is_active = TRUE
              AND p.is_active = TRUE AND p.status = 'published'
            """,
            (user_id, variant_id),
        )
        row = cur.fetchone()
        return int(row["quantity"]) if row else 0


def upsert_cart_item(user_id: int, variant_id: int, new_quantity: int) -> str:
    """Додати, оновити або видалити конкретний SKU-варіант у кошику."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Якщо кількість дорівнює 0 — прибираємо позицію з кошика
        if new_quantity == 0:
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND variant_id = %s",
                (user_id, variant_id),
            )
            return "DELETE"

        # 2. Зберігаємо або оновлюємо кількість позиції через ON CONFLICT
        cur.execute(
            """
            INSERT INTO cart_items (user_id, variant_id, quantity, updated_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (user_id, variant_id)
            DO UPDATE SET quantity = EXCLUDED.quantity, updated_at = now()
            """,
            (user_id, variant_id, new_quantity),
        )
        return "UPSERT"


def remove_cart_item(user_id: int, variant_id: int) -> bool:
    """Видалити конкретний SKU-варіант із кошика користувача."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM cart_items
            WHERE user_id = %s AND variant_id = %s
            RETURNING id
            """,
            (user_id, variant_id),
        )
        return cur.fetchone() is not None


def find_promo_code(code: str) -> dict | None:
    """Знайти промокод у таблиці promo_codes без урахування регістру."""
    clean_code = code.strip().upper()
    if not clean_code:
        return None
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, code, discount_type, discount_value,
                   min_order_total, valid_until
            FROM promo_codes
            WHERE UPPER(code) = %s
            """,
            (clean_code,),
        )
        return cur.fetchone()
