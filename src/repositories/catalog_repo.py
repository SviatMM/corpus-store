"""Репозиторій каталогу, фасетів, пагінації, локацій і залишків (без N+1)."""

from decimal import Decimal

from db.connection import escape_ilike, get_connection, money_float
from logic.catalog import expand_color_filter_values, normalize_catalog_color
from repositories import model_repo

_SIZE_ORDER: dict[str, int] = {
    "XXS": 0,
    "XS": 1,
    "S": 2,
    "M": 3,
    "L": 4,
    "XL": 5,
    "XXL": 6,
    "XXXL": 7,
}

_SORT_ORDER_SQL: dict[str, str] = {
    "default": (
        "CASE WHEN EXISTS ("
        "SELECT 1 FROM product_variants pv "
        "JOIN inventory inv ON inv.variant_id = pv.id "
        "JOIN locations loc ON loc.id = inv.location_id "
        "WHERE pv.product_id = p.id AND pv.is_active = TRUE "
        "AND loc.is_active = TRUE "
        "AND (inv.stock_qty - inv.reserved_qty) > 0"
        ") THEN 1 ELSE 0 END DESC, p.id ASC"
    ),
    "price_asc": (
        "(SELECT MIN(pv.price) FROM product_variants pv "
        "WHERE pv.product_id = p.id AND pv.is_active = TRUE) ASC NULLS LAST, p.id ASC"
    ),
    "price_desc": (
        "(SELECT MIN(pv.price) FROM product_variants pv "
        "WHERE pv.product_id = p.id AND pv.is_active = TRUE) DESC NULLS LAST, p.id ASC"
    ),
    "newest": "p.id DESC",
}


def _size_sort_key(size: str) -> tuple[int, int, str]:
    """Визначити природний порядок розмірів: одяг, взуття, One Size / об'єм."""
    # 1. Класифікуємо розмір у групу для зрозумілого сортування в UI-фасетах
    upper = size.strip().upper()
    if upper in _SIZE_ORDER:
        return (0, _SIZE_ORDER[upper], upper)
    if upper.isdigit():
        return (1, int(upper), upper)
    return (2, 0, upper)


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


def attach_product_relations(cur, products: list[dict]) -> list[dict]:
    """Пакетно прикріпити SKU, залишки по 5 локаціях, фото й колекції (без N+1)."""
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

    # 2. Завантажуємо всі активні SKU-варіанти одним запитом
    cur.execute(
        """
        SELECT id, product_id, sku, size, color, weight_grams, price
        FROM product_variants
        WHERE product_id = ANY(%s)
          AND is_active = TRUE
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

    # 4. Завантажуємо фото з product_images (пакшот завжди першим, далі деталі й моделі)
    cur.execute(
        """
        SELECT id, product_id, variant_id, url, sort_order, is_primary,
               media_asset_id, image_role, model_id, worn_size_note,
               source_model_look_id
        FROM product_images
        WHERE product_id = ANY(%s)
        ORDER BY is_primary DESC,
                 CASE image_role
                     WHEN 'product_studio' THEN 0
                     WHEN 'product_detail' THEN 1
                     ELSE 2
                 END,
                 sort_order,
                 id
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


def _build_product_filters(
    *,
    query: str = "",
    category: str = "",
    collection: str | None = None,
    size: str | None = None,
    color: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    in_stock: bool = False,
    location_id: int | None = None,
) -> tuple[str, list[object]]:
    """Побудувати параметризований блок WHERE і список параметрів каталогу."""
    # 1. Базові умови вітрини: лише активні опубліковані моделі
    conditions: list[str] = ["p.is_active = TRUE", "p.status = 'published'"]
    params: list[object] = []

    # 2. Фільтруємо за категорією (назва або slug) та опублікованою колекцією
    clean_category = category.strip()
    if clean_category and clean_category != "Усі":
        conditions.append(
            "(c.name = %s OR pc.name = %s "
            "OR LOWER(c.slug) = LOWER(%s) OR LOWER(pc.slug) = LOWER(%s))"
        )
        params.extend([clean_category] * 4)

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

    # 3. Додаємо безпечний повнотекстовий пошук ILIKE з екрануванням ESCAPE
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
                      AND pv.is_active = TRUE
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

    # 4. Об'єднуємо фільтр активних SKU, фасети та залишки в один атомарний EXISTS
    variant_conditions: list[str] = ["pv.product_id = p.id", "pv.is_active = TRUE"]
    variant_params: list[object] = []

    clean_size = (size or "").strip()
    if clean_size:
        variant_conditions.append("LOWER(pv.size) = LOWER(%s)")
        variant_params.append(clean_size)

    clean_color = (color or "").strip()
    if clean_color:
        color_variants = expand_color_filter_values(clean_color)
        if len(color_variants) == 1:
            variant_conditions.append("LOWER(pv.color) = %s")
            variant_params.append(color_variants[0])
        elif color_variants:
            variant_conditions.append("LOWER(pv.color) = ANY(%s)")
            variant_params.append(color_variants)

    if min_price is not None:
        variant_conditions.append("pv.price >= %s")
        variant_params.append(min_price)

    if max_price is not None:
        variant_conditions.append("pv.price <= %s")
        variant_params.append(max_price)

    if location_id is not None:
        variant_conditions.append(
            """
            EXISTS (
                SELECT 1
                FROM inventory inv
                JOIN locations loc ON loc.id = inv.location_id
                WHERE inv.variant_id = pv.id
                  AND inv.location_id = %s
                  AND loc.is_active = TRUE
                  AND (inv.stock_qty - inv.reserved_qty) > 0
            )
            """
        )
        variant_params.append(location_id)
    elif in_stock:
        variant_conditions.append(
            """
            EXISTS (
                SELECT 1
                FROM inventory inv
                JOIN locations loc ON loc.id = inv.location_id
                WHERE inv.variant_id = pv.id
                  AND loc.is_active = TRUE
                  AND (inv.stock_qty - inv.reserved_qty) > 0
            )
            """
        )

    variant_where = " AND ".join(variant_conditions)
    conditions.append(
        f"EXISTS (SELECT 1 FROM product_variants pv WHERE {variant_where})"
    )
    params.extend(variant_params)

    # 5. Повертаємо готовий параметризований WHERE та значення параметрів
    return "WHERE " + " AND ".join(conditions), params


def search_products(
    query: str = "",
    category: str = "",
    collection: str | None = None,
    size: str | None = None,
    color: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    in_stock: bool = False,
    location_id: int | None = None,
) -> list[dict]:
    """Знайти опубліковані моделі за текстом, категорією, колекцією і фасетами."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Будуємо параметризовані умови WHERE для всіх активних фільтрів
        where_sql, params = _build_product_filters(
            query=query,
            category=category,
            collection=collection,
            size=size,
            color=color,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            location_id=location_id,
        )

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
        return attach_product_relations(cur, cur.fetchall())


def search_products_page(
    *,
    query: str = "",
    category: str = "",
    collection: str | None = None,
    size: str | None = None,
    color: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    in_stock: bool = False,
    location_id: int | None = None,
    sort: str = "default",
    page: int = 1,
    limit: int = 50,
) -> tuple[list[dict], int]:
    """Завантажити одну сторінку каталогу з фасетами, сортуванням і загальним COUNT."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Будуємо параметризовані фільтри WHERE та безпечний ORDER BY зі словника
        where_sql, params = _build_product_filters(
            query=query,
            category=category,
            collection=collection,
            size=size,
            color=color,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            location_id=location_id,
        )
        order_sql = _SORT_ORDER_SQL.get(sort, _SORT_ORDER_SQL["default"])
        offset = (page - 1) * limit

        # 2. Рахуємо загальну кількість знайдених моделей для коректної пагінації
        cur.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM products p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            {where_sql}
            """,
            params,
        )
        total = int(cur.fetchone()["total"])
        if total == 0:
            return [], 0

        # 3. Завантажуємо лише поточну сторінку та пакетно приєднуємо SKU, фото й сток
        cur.execute(
            f"""
            SELECT p.id, p.slug, p.name, p.brand, p.description, p.safety_cert,
                   p.status, c.name AS category,
                   COALESCE(pc.name, c.name) AS root_category
            FROM products p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            {where_sql}
            ORDER BY {order_sql}
            LIMIT %s OFFSET %s
            """,
            [*params, limit, offset],
        )
        return attach_product_relations(cur, cur.fetchall()), total


def get_catalog_facets() -> dict:
    """Повернути доступні фасети каталогу: розміри, кольори, ціни та локації."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Агрегуємо унікальні розміри, кольори та діапазон цін опублікованих моделей
        cur.execute(
            """
            SELECT
                COALESCE(
                    ARRAY_AGG(DISTINCT pv.size) FILTER (WHERE pv.size IS NOT NULL),
                    ARRAY[]::TEXT[]
                ) AS sizes,
                COALESCE(
                    ARRAY_AGG(DISTINCT pv.color ORDER BY pv.color)
                        FILTER (WHERE pv.color IS NOT NULL),
                    ARRAY[]::TEXT[]
                ) AS colors,
                MIN(pv.price) AS min_price,
                MAX(pv.price) AS max_price
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE p.is_active = TRUE
              AND p.status = 'published'
              AND pv.is_active = TRUE
            """
        )
        agg = cur.fetchone() or {}

        # 2. Завантажуємо активні локації (склад + простори) для фільтра наявності
        cur.execute(
            """
            SELECT id, code, name, city
            FROM locations
            WHERE is_active = TRUE
            ORDER BY CASE WHEN location_type = 'warehouse' THEN 0 ELSE 1 END, id
            """
        )
        locations = cur.fetchall()

        # 3. Сортуємо розміри, нормалізуємо двомовні кольори без дублів у фасетах
        raw_sizes = agg.get("sizes") or []
        raw_colors = agg.get("colors") or []
        canonical_colors: dict[str, str] = {}
        for raw_color in raw_colors:
            normalized = normalize_catalog_color(str(raw_color))
            if normalized:
                canonical_colors.setdefault(normalized.casefold(), normalized)
        min_price = (
            money_float(agg["min_price"]) if agg.get("min_price") is not None else 0.0
        )
        max_price = (
            money_float(agg["max_price"]) if agg.get("max_price") is not None else 0.0
        )
        return {
            "sizes": sorted(raw_sizes, key=_size_sort_key),
            "colors": sorted(canonical_colors.values(), key=str.casefold),
            "min_price": min_price,
            "max_price": max_price,
            "locations": locations,
        }


def get_product_by_slug(slug: str) -> dict | None:
    """Завантажити картку опублікованої моделі за slug із SKU, фото й Lookbook."""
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

        # 2. Прикріплюємо SKU-варіанти, залишки, зображення й колекції
        enriched = attach_product_relations(cur, [product])[0]

        # 3. Завантажуємо активні сцени Lookbook опублікованих колекцій із цією моделлю
        cur.execute(
            """
            SELECT lb.id, lb.code, lb.title, lb.image_url
            FROM lookbook_products lp
            JOIN lookbooks lb ON lb.id = lp.lookbook_id
            JOIN collections col ON col.id = lb.collection_id
            WHERE lp.product_id = %s
              AND lb.is_active = TRUE
              AND col.status = 'published'
            ORDER BY lb.sort_order, lb.id
            """,
            (enriched["id"],),
        )
        enriched["lookbooks"] = cur.fetchall()

        # 3b. Завантажуємо опубліковані фулл-луки моделей, де одягнена ця річ
        enriched["model_looks"] = model_repo.list_public_looks_for_product(
            cur, int(enriched["id"])
        )

        # 4. Повертаємо повну картку моделі з образами Lookbook і фулл-луками
        return enriched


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


def _load_published_lookbook_subjects(
    cur,
    lookbook_ids: list[int],
) -> dict[int, list[dict]]:
    """Пакетно завантажити персонажів, пошарові товари й активні SKU без N+1."""
    # 1. Ініціалізуємо порожні списки персонажів для кожного образу Lookbook
    subjects_by_lb: dict[int, list[dict]] = {lid: [] for lid in lookbook_ids}
    if not lookbook_ids:
        return subjects_by_lb

    # 2. Завантажуємо всіх персонажів lookbook_subjects із даними моделі й фулл-лука
    cur.execute(
        """
        SELECT ls.id, ls.lookbook_id, ls.code, ls.title, ls.portrait_image_url,
               ls.hotspot_x, ls.hotspot_y, ls.zoom_scale, ls.sort_order,
               ls.model_id, ls.model_look_id,
               bm.code AS model_code, bm.slug AS model_slug,
               bm.display_name AS model_display_name,
               bm.height_cm AS model_height_cm,
               ml.code AS model_look_code
        FROM lookbook_subjects ls
        LEFT JOIN brand_models bm
            ON bm.id = ls.model_id AND bm.is_public = TRUE AND bm.is_active = TRUE
        LEFT JOIN model_looks ml
            ON ml.id = ls.model_look_id AND ml.status = 'published'
        WHERE ls.lookbook_id = ANY(%s)
        ORDER BY ls.sort_order, ls.id
        """,
        (lookbook_ids,),
    )
    subject_rows = cur.fetchall()
    if not subject_rows:
        return subjects_by_lb

    subject_ids = [int(row["id"]) for row in subject_rows]
    items_by_subject: dict[int, list[dict]] = {sid: [] for sid in subject_ids}

    # 3. Завантажуємо пошарові елементи лише для опублікованих активних товарів
    cur.execute(
        """
        SELECT lsi.id, lsi.subject_id, lsi.product_id,
               p.slug AS product_slug,
               p.name AS product_name,
               lsi.layer_group, lsi.layer_order, lsi.layer_note
        FROM lookbook_subject_items lsi
        JOIN products p ON p.id = lsi.product_id
        WHERE lsi.subject_id = ANY(%s)
          AND p.status = 'published'
          AND p.is_active = TRUE
        ORDER BY lsi.layer_order, lsi.id
        """,
        (subject_ids,),
    )
    item_rows = cur.fetchall()
    product_ids = list({int(row["product_id"]) for row in item_rows})

    # 4. Пакетно завантажуємо головні фото й активні SKU із залишками по всіх локаціях
    primary_img_by_prod: dict[int, str] = {}
    raw_vars_by_prod: dict[int, list[dict]] = {pid: [] for pid in product_ids}
    if product_ids:
        cur.execute(
            """
            SELECT DISTINCT ON (product_id) product_id, url
            FROM product_images
            WHERE product_id = ANY(%s)
            ORDER BY
                product_id,
                is_primary DESC,
                CASE image_role
                    WHEN 'product_studio' THEN 0
                    WHEN 'product_detail' THEN 1
                    ELSE 2
                END,
                sort_order,
                id
            """,
            (product_ids,),
        )
        for img_row in cur.fetchall():
            primary_img_by_prod[int(img_row["product_id"])] = img_row["url"]

        cur.execute(
            """
            SELECT pv.id, pv.product_id, pv.sku, pv.size, pv.color, pv.price,
                   COALESCE(
                       SUM(
                           CASE
                               WHEN loc.id IS NOT NULL
                               THEN GREATEST(0, inv.stock_qty - inv.reserved_qty)
                               ELSE 0
                           END
                       ),
                       0
                   ) AS available_qty
            FROM product_variants pv
            LEFT JOIN inventory inv ON inv.variant_id = pv.id
            LEFT JOIN locations loc
                ON loc.id = inv.location_id AND loc.is_active = TRUE
            WHERE pv.product_id = ANY(%s)
              AND pv.is_active = TRUE
            GROUP BY pv.id
            ORDER BY pv.id
            """,
            (product_ids,),
        )
        for var_row in cur.fetchall():
            raw_vars_by_prod[int(var_row["product_id"])].append(var_row)

    # 5. Обчислюємо базову Decimal-ціну та форматуємо SKU-варіанти за O(1)
    price_by_prod: dict[int, float] = {}
    variants_by_prod: dict[int, list[dict]] = {}
    for pid in product_ids:
        prod_vars = raw_vars_by_prod.get(pid, [])
        if prod_vars:
            base_dec = min(Decimal(str(v["price"])) for v in prod_vars)
            price_by_prod[pid] = money_float(base_dec)
            variants_by_prod[pid] = [
                {
                    "id": int(v["id"]),
                    "sku": v["sku"],
                    "size": v["size"],
                    "color": v["color"],
                    "available_qty": int(v["available_qty"]),
                    "price_override": (
                        money_float(v["price"])
                        if Decimal(str(v["price"])) != base_dec
                        else None
                    ),
                }
                for v in prod_vars
            ]
        else:
            price_by_prod[pid] = 0.0
            variants_by_prod[pid] = []

    for item in item_rows:
        pid = int(item["product_id"])
        items_by_subject[int(item["subject_id"])].append(
            {
                "id": int(item["id"]),
                "product_id": pid,
                "product_slug": item["product_slug"],
                "product_name": item["product_name"],
                "price": price_by_prod.get(pid, 0.0),
                "image_url": primary_img_by_prod.get(pid),
                "layer_group": item["layer_group"],
                "layer_order": int(item["layer_order"]),
                "layer_note": item["layer_note"],
                "variants": [dict(v) for v in variants_by_prod.get(pid, [])],
            }
        )

    # 6. Прикріплюємо відформатованих персонажів до відповідних сцен Lookbook
    for subj in subject_rows:
        sid = int(subj["id"])
        model_info = (
            {
                "id": int(subj["model_id"]),
                "code": subj["model_code"],
                "slug": subj["model_slug"],
                "display_name": subj["model_display_name"],
                "height_cm": subj["model_height_cm"],
            }
            if subj.get("model_slug") is not None
            else None
        )
        subjects_by_lb[int(subj["lookbook_id"])].append(
            {
                "id": sid,
                "code": subj["code"],
                "title": subj["title"],
                "portrait_image_url": subj["portrait_image_url"],
                "hotspot_x": float(subj["hotspot_x"]),
                "hotspot_y": float(subj["hotspot_y"]),
                "zoom_scale": float(subj["zoom_scale"]),
                "sort_order": int(subj["sort_order"]),
                "model_look_id": (
                    subj["model_look_id"]
                    if subj["model_look_code"] is not None
                    else None
                ),
                "model_look_code": subj["model_look_code"],
                "model": model_info,
                "items": items_by_subject.get(sid, []),
            }
        )
    return subjects_by_lb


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
                   lb.code, lb.title, lb.subtitle, lb.image_url, lb.sort_order,
                   va.url AS video_url
            FROM lookbooks lb
            JOIN collections c ON c.id = lb.collection_id
            LEFT JOIN media_assets va
                ON va.id = lb.video_asset_id
                AND va.status = 'published'
                AND va.is_public = TRUE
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

        # 3. Пакетно завантажуємо інтерактивних персонажів, шари й активні варіанти
        subjects_by_lb = _load_published_lookbook_subjects(cur, lookbook_ids)

        # 4. Форматуємо публічний контракт Lookbook із двозначним індексом 01..N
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
                "video_url": lb["video_url"],
                "sort_order": lb["sort_order"],
                "slugs": slugs_by_lb.get(lb["id"], []),
                "subjects": subjects_by_lb.get(lb["id"], []),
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
                WHERE pv.id = %s
                  AND pv.is_active = TRUE
                  AND p.is_active = TRUE
                  AND p.status = 'published'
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
                WHERE pv.id = %s
                  AND pv.is_active = TRUE
                  AND p.is_active = TRUE
                  AND p.status = 'published'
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
