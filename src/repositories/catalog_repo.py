"""Репозиторій каталогу, категорій, локацій і залишків inventory (без N+1)."""

from db.connection import escape_ilike, get_connection, money_float


def list_locations() -> list[dict]:
    """Завантажити Центральний склад і 4 фізичні магазини з таблиці locations."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, code, location_type, name, city, address, is_active
            FROM locations
            WHERE is_active = TRUE
            ORDER BY CASE WHEN location_type = 'warehouse' THEN 0 ELSE 1 END, id
            """
        )
        return cur.fetchall()


def list_categories() -> list[dict]:
    """Завантажити дерево категорій і підкатегорій із таблиці categories."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT c.id, c.slug, c.name, c.parent_id, p.name AS parent_name
            FROM categories c
            LEFT JOIN categories p ON p.id = c.parent_id
            ORDER BY COALESCE(c.parent_id, c.id), c.id
            """
        )
        return cur.fetchall()


def _attach_product_relations(cur, products: list[dict]) -> list[dict]:
    """Пакетно прикріпити SKU, залишки по 5 локаціях і фото (без N+1)."""
    if not products:
        return []

    # 1. Індексуємо моделі за id для O(1) прив'язки пов'язаних рядків
    by_prod: dict[int, dict] = {}
    for prod in products:
        prod["variants"] = []
        prod["images"] = []
        prod["primary_image"] = None
        prod["collections"] = []
        by_prod[prod["id"]] = prod
    product_ids = list(by_prod.keys())

    # 2. Завантажуємо всі SKU-варіанти одним запитом
    cur.execute(
        """
        SELECT id, product_id, sku, size, color, weight_grams, price
        FROM product_variants
        WHERE product_id = ANY(%s)
        ORDER BY id
        """,
        (product_ids,),
    )
    by_var: dict[int, dict] = {}
    for variant in cur.fetchall():
        variant["price"] = money_float(variant["price"])
        variant["warehouse_available_qty"] = 0
        variant["warehouse_reserved_qty"] = 0
        variant["total_available_qty"] = 0
        variant["locations"] = []
        by_var[variant["id"]] = variant
        by_prod[variant["product_id"]]["variants"].append(variant)

    # 3. Завантажуємо залишки inventory по Складу й 4 магазинах одним запитом
    if by_var:
        cur.execute(
            """
            SELECT inv.variant_id, inv.location_id, inv.stock_qty, inv.reserved_qty,
                   l.code, l.location_type, l.name, l.city
            FROM inventory inv
            JOIN locations l ON l.id = inv.location_id
            WHERE inv.variant_id = ANY(%s) AND l.is_active = TRUE
            ORDER BY CASE WHEN l.location_type = 'warehouse' THEN 0 ELSE 1 END, l.id
            """,
            (list(by_var.keys()),),
        )
        for row in cur.fetchall():
            avail = max(0, row["stock_qty"] - row["reserved_qty"])
            var = by_var[row["variant_id"]]
            var["total_available_qty"] += avail
            if row["location_type"] == "warehouse":
                var["warehouse_available_qty"] += avail
                var["warehouse_reserved_qty"] += row["reserved_qty"]
            var["locations"].append(
                {
                    "location_id": row["location_id"],
                    "code": row["code"],
                    "location_type": row["location_type"],
                    "name": row["name"],
                    "city": row["city"],
                    "stock_qty": row["stock_qty"],
                    "reserved_qty": row["reserved_qty"],
                    "available_qty": avail,
                }
            )

    # 4. Завантажуємо фото з product_images і фіксуємо primary_image
    cur.execute(
        """
        SELECT id, product_id, variant_id, url, sort_order, is_primary
        FROM product_images
        WHERE product_id = ANY(%s)
        ORDER BY is_primary DESC, sort_order, id
        """,
        (product_ids,),
    )
    for img in cur.fetchall():
        prod = by_prod[img["product_id"]]
        prod["images"].append(img)
        if prod["primary_image"] is None:
            prod["primary_image"] = img["url"]

    # 5. Пакетно завантажуємо опубліковані колекції (M:N) для кожної моделі
    cur.execute(
        """
        SELECT cp.product_id, c.id, c.code, c.slug, c.title
        FROM collection_products cp
        JOIN collections c ON c.id = cp.collection_id
        WHERE cp.product_id = ANY(%s)
          AND c.status = 'published'
        ORDER BY c.sort_order, c.id
        """,
        (product_ids,),
    )
    for row in cur.fetchall():
        by_prod[row["product_id"]]["collections"].append(
            {
                "id": row["id"],
                "code": row["code"],
                "slug": row["slug"],
                "title": row["title"],
            }
        )

    return products


def search_products(
    query: str = "",
    category: str = "",
    collection: str | None = None,
) -> list[dict]:
    """Знайти опубліковані моделі за текстом, категорією й колекцією з SKU та фото."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Перевіряємо фільтри пошуку й будуємо параметризований WHERE з ESCAPE
        conditions = ["p.is_active = TRUE", "p.status = 'published'"]
        params: list[str] = []

        if category and category != "Усі":
            conditions.append("(c.name = %s OR pc.name = %s)")
            params.extend([category, category])

        clean_collection = (collection or "").strip()
        if clean_collection and clean_collection != "Усі":
            conditions.append(
                """
                EXISTS (
                    SELECT 1
                    FROM collection_products cp
                    JOIN collections col ON col.id = cp.collection_id
                    WHERE cp.product_id = p.id
                      AND col.status = 'published'
                      AND LOWER(col.slug) = LOWER(%s)
                )
                """
            )
            params.append(clean_collection)

        clean_query = query.strip()
        if clean_query:
            pattern = f"%{escape_ilike(clean_query)}%"
            conditions.append(
                r"""
                (
                    p.name ILIKE %s ESCAPE '\'
                    OR p.brand ILIKE %s ESCAPE '\'
                    OR c.name ILIKE %s ESCAPE '\'
                    OR EXISTS (
                        SELECT 1 FROM product_variants pv
                        WHERE pv.product_id = p.id
                          AND (
                              pv.size ILIKE %s ESCAPE '\'
                              OR pv.color ILIKE %s ESCAPE '\'
                              OR pv.sku ILIKE %s ESCAPE '\'
                          )
                    )
                )
                """
            )
            params.extend([pattern] * 6)

        where_sql = "WHERE " + " AND ".join(conditions)

        # 2. Завантажуємо опубліковані моделі з категоріями та приєднуємо зв'язки
        cur.execute(
            f"""
            SELECT p.id, p.slug, p.name, p.brand, p.description, p.safety_cert,
                   p.status, c.name AS category,
                   COALESCE(pc.name, c.name) AS root_category
            FROM products p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            {where_sql}
            ORDER BY p.id
            """,
            params,
        )
        return _attach_product_relations(cur, cur.fetchall())


def get_product_by_slug(slug: str) -> dict | None:
    """Завантажити картку опублікованої моделі за slug із SKU, залишками й фото."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо опубліковану модель із категорією за унікальним slug
        cur.execute(
            """
            SELECT p.id, p.slug, p.name, p.brand, p.description, p.safety_cert,
                   p.status, c.name AS category,
                   COALESCE(pc.name, c.name) AS root_category
            FROM products p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            WHERE p.slug = %s AND p.is_active = TRUE AND p.status = 'published'
            """,
            (slug.strip(),),
        )
        product = cur.fetchone()
        if product is None:
            return None

        # 2. Повертаємо збагачену картку моделі з варіантами, фото й колекціями
        return _attach_product_relations(cur, [product])[0]


def list_published_collections() -> list[dict]:
    """Завантажити опубліковані колекції з кількістю та slug-переліком живих моделей."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо опубліковані колекції у канонічному порядку sort_order
        cur.execute(
            """
            SELECT id, code, slug, title, subtitle, season, description,
                   cover_image_url, status, release_at, sort_order
            FROM collections
            WHERE status = 'published'
            ORDER BY sort_order, id
            """
        )
        rows = cur.fetchall()
        if not rows:
            return []

        # 2. Пакетно завантажуємо slug-и лише опублікованих активних моделей колекцій
        collection_ids = [row["id"] for row in rows]
        cur.execute(
            """
            SELECT cp.collection_id, p.slug
            FROM collection_products cp
            JOIN products p ON p.id = cp.product_id
            WHERE cp.collection_id = ANY(%s)
              AND p.status = 'published'
              AND p.is_active = TRUE
            ORDER BY cp.sort_order, cp.product_id
            """,
            (collection_ids,),
        )
        slugs_by_col: dict[int, list[str]] = {cid: [] for cid in collection_ids}
        for link in cur.fetchall():
            slugs_by_col[link["collection_id"]].append(link["slug"])

        # 3. Форматуємо публічний контракт колекцій і повертаємо список
        result: list[dict] = []
        for row in rows:
            slugs = slugs_by_col.get(row["id"], [])
            result.append(
                {
                    "id": row["id"],
                    "code": row["code"],
                    "slug": row["slug"],
                    "title": row["title"],
                    "subtitle": row["subtitle"],
                    "season": row["season"],
                    "description": row["description"],
                    "cover_image_url": row["cover_image_url"],
                    "status": row["status"],
                    "release_at": row["release_at"].isoformat()
                    if row["release_at"]
                    else None,
                    "sort_order": row["sort_order"],
                    "product_count": len(slugs),
                    "product_slugs": slugs,
                }
            )
        return result


def list_published_lookbooks() -> list[dict]:
    """Завантажити активні образи Lookbook опублікованих колекцій без N+1."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо активні образи Lookbook, прив'язані до опублікованих колекцій
        cur.execute(
            """
            SELECT lb.id, lb.collection_id,
                   c.slug AS collection_slug,
                   c.code AS collection_code,
                   c.title AS collection_title,
                   lb.code, lb.title, lb.subtitle, lb.image_url, lb.sort_order
            FROM lookbooks lb
            JOIN collections c ON c.id = lb.collection_id
            WHERE lb.is_active = TRUE AND c.status = 'published'
            ORDER BY lb.sort_order, lb.id
            """
        )
        rows = cur.fetchall()
        if not rows:
            return []

        # 2. Пакетно завантажуємо slug-и опублікованих активних речей для кожного образу
        lookbook_ids = [row["id"] for row in rows]
        cur.execute(
            """
            SELECT lp.lookbook_id, p.slug
            FROM lookbook_products lp
            JOIN products p ON p.id = lp.product_id
            WHERE lp.lookbook_id = ANY(%s)
              AND p.status = 'published'
              AND p.is_active = TRUE
            ORDER BY lp.sort_order, lp.product_id
            """,
            (lookbook_ids,),
        )
        slugs_by_lb: dict[int, list[str]] = {lid: [] for lid in lookbook_ids}
        for link in cur.fetchall():
            slugs_by_lb[link["lookbook_id"]].append(link["slug"])

        # 3. Форматуємо публічний контракт Lookbook із двозначним індексом 01..N
        return [
            {
                "id": lb["id"],
                "collection_id": lb["collection_id"],
                "collection_slug": lb["collection_slug"],
                "collection_code": lb["collection_code"],
                "collection_title": lb["collection_title"],
                "code": lb["code"],
                "index": f"{lb['sort_order']:02d}",
                "title": lb["title"],
                "subtitle": lb["subtitle"],
                "image_url": lb["image_url"],
                "sort_order": lb["sort_order"],
                "slugs": slugs_by_lb.get(lb["id"], []),
            }
            for lb in rows
        ]


def get_variant_stock_summary(
    variant_id: int,
    location_id: int | None = None,
) -> dict | None:
    """Завантажити опублікований SKU та його вільний залишок у точці або по мережі."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо залишок для конкретної точки або сумарно по мережі
        if location_id is not None:
            cur.execute(
                """
                SELECT pv.id, pv.sku, pv.size, pv.color, pv.price, p.name,
                       COALESCE(inv.stock_qty, 0) AS stock_qty,
                       COALESCE(inv.reserved_qty, 0) AS reserved_qty,
                       l.name AS location_name
                FROM product_variants pv
                JOIN products p ON p.id = pv.product_id
                JOIN locations l ON l.id = %s AND l.is_active = TRUE
                LEFT JOIN inventory inv
                    ON inv.variant_id = pv.id AND inv.location_id = l.id
                WHERE pv.id = %s AND p.is_active = TRUE AND p.status = 'published'
                """,
                (location_id, variant_id),
            )
        else:
            cur.execute(
                """
                SELECT pv.id, pv.sku, pv.size, pv.color, pv.price, p.name,
                       COALESCE(SUM(inv.stock_qty), 0) AS stock_qty,
                       COALESCE(SUM(inv.reserved_qty), 0) AS reserved_qty,
                       'Складі та магазинах' AS location_name
                FROM product_variants pv
                JOIN products p ON p.id = pv.product_id
                LEFT JOIN inventory inv ON inv.variant_id = pv.id
                WHERE pv.id = %s AND p.is_active = TRUE AND p.status = 'published'
                GROUP BY pv.id, p.name
                """,
                (variant_id,),
            )

        # 2. Рахуємо доступний залишок без зарезервованих одиниць і повертаємо рядок
        row = cur.fetchone()
        if row:
            row["price"] = money_float(row["price"])
            row["available_qty"] = max(
                0, int(row["stock_qty"]) - int(row["reserved_qty"])
            )
        return row
