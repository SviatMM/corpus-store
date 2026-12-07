"""Репозиторій обраних моделей (wishlist_items) без N+1-запитів."""

from core.exceptions import NotFoundError
from db.connection import get_connection
from repositories.catalog_repo import attach_product_relations


def _fetch_wishlist_product_ids(cur, user_id: int) -> list[int]:
    """Завантажити ID опублікованих моделей у wishlist у межах поточного курсора."""
    # 1. Вибираємо лише опубліковані активні товари користувача за датою додавання
    cur.execute(
        """
        SELECT w.product_id
        FROM wishlist_items w
        JOIN products p ON p.id = w.product_id
        WHERE w.user_id = %s
          AND p.is_active = TRUE
          AND p.status = 'published'
        ORDER BY w.created_at DESC, w.id DESC
        """,
        (user_id,),
    )

    # 2. Повертаємо плоский список цілих ідентифікаторів моделей
    return [int(row["product_id"]) for row in cur.fetchall()]


def get_wishlist_product_ids(user_id: int) -> list[int]:
    """Повернути перелік ID опублікованих моделей у wishlist користувача."""
    # 1. Відкриваємо з'єднання з PostgreSQL та читаємо ID обраних моделей
    with get_connection() as conn, conn.cursor() as cur:
        return _fetch_wishlist_product_ids(cur, user_id)


def list_wishlist_products(user_id: int) -> list[dict]:
    """Повернути повні картки опублікованих моделей із wishlist за датою додавання."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо обрані опубліковані моделі у порядку w.created_at DESC
        cur.execute(
            """
            SELECT p.id, p.slug, p.name, p.brand, p.description, p.safety_cert,
                   p.status, c.name AS category,
                   COALESCE(pc.name, c.name) AS root_category,
                   w.created_at AS saved_at
            FROM wishlist_items w
            JOIN products p ON p.id = w.product_id
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            WHERE w.user_id = %s
              AND p.is_active = TRUE
              AND p.status = 'published'
            ORDER BY w.created_at DESC, w.id DESC
            """,
            (user_id,),
        )
        rows = cur.fetchall()
        for row in rows:
            row["saved_at"] = row["saved_at"].isoformat() if row["saved_at"] else None

        # 2. Пакетно прикріплюємо SKU, залишки, фото й колекції та повертаємо список
        return attach_product_relations(cur, rows)


def add_wishlist_item(user_id: int, product_id: int) -> list[int]:
    """Додати опубліковану модель у wishlist (ідемпотентно) й повернути ID-список."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Перевіряємо, що модель існує, активна й опублікована на вітрині
        cur.execute(
            """
            SELECT id
            FROM products
            WHERE id = %s AND status = 'published' AND is_active = TRUE
            """,
            (product_id,),
        )
        if cur.fetchone() is None:
            raise NotFoundError(f"Товар #{product_id} не знайдено")

        # 2. Зберігаємо зв'язок користувач-товар без помилки при повторному кліку
        cur.execute(
            """
            INSERT INTO wishlist_items (user_id, product_id)
            VALUES (%s, %s)
            ON CONFLICT (user_id, product_id) DO NOTHING
            """,
            (user_id, product_id),
        )

        # 3. Повертаємо оновлений список ID обраних моделей користувача
        return _fetch_wishlist_product_ids(cur, user_id)


def remove_wishlist_item(user_id: int, product_id: int) -> list[int]:
    """Видалити модель із wishlist користувача та повернути оновлений ID-список."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Видаляємо позицію тільки для поточного власника (захист від IDOR)
        cur.execute(
            """
            DELETE FROM wishlist_items
            WHERE user_id = %s AND product_id = %s
            """,
            (user_id, product_id),
        )

        # 2. Повертаємо актуальний перелік ID обраних моделей користувача
        return _fetch_wishlist_product_ids(cur, user_id)
