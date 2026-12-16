"""Репозиторій Студії каталогу (PIM): колекції, чернетки, SKU, фото й публікація."""

from decimal import Decimal

import psycopg

from core.exceptions import ConflictError, ForbiddenError, NotFoundError, StoreError
from db.connection import get_connection, money_float, write_outbox
from repositories.audit_repo import record_audit_log
from schemas.catalog_studio import (
    StudioCollectionCreate,
    StudioCollectionUpdate,
    StudioImageCreate,
    StudioLookbookCreate,
    StudioLookbookSubjectCreate,
    StudioLookbookSubjectUpdate,
    StudioLookbookUpdate,
    StudioProductCreate,
    StudioProductUpdate,
    StudioVariantCreate,
    StudioVariantUpdate,
)


def _format_collection_row(row: dict, linked_products: list[dict]) -> dict:
    """Відформатувати рядок колекції для Студії каталогу з переліком моделей."""
    product_ids = [item["id"] for item in linked_products]
    product_slugs = [item["slug"] for item in linked_products]
    published_count = sum(
        1
        for item in linked_products
        if item["status"] == "published" and item["is_active"]
    )
    return {
        "id": row["id"],
        "code": row["code"],
        "slug": row["slug"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "season": row["season"],
        "description": row["description"],
        "cover_image_url": row["cover_image_url"],
        "status": row["status"],
        "release_at": row["release_at"].isoformat() if row["release_at"] else None,
        "sort_order": row["sort_order"],
        "created_by_user_id": row["created_by_user_id"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "product_ids": product_ids,
        "product_slugs": product_slugs,
        "product_count": len(product_ids),
        "published_product_count": published_count,
    }


def _load_collection_by_id(cur, collection_id: int) -> dict:
    """Завантажити повну картку однієї колекції зі зв'язаними моделями."""
    # 1. Завантажуємо заголовок колекції за ідентифікатором
    cur.execute(
        """
        SELECT id, code, slug, title, subtitle, season, description,
               cover_image_url, status, release_at, sort_order,
               created_by_user_id, created_at
        FROM collections
        WHERE id = %s
        """,
        (collection_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("Колекцію не знайдено")

    # 2. Завантажуємо прив'язані моделі в порядку sort_order і повертаємо JSON
    cur.execute(
        """
        SELECT p.id, p.slug, p.status, p.is_active
        FROM collection_products cp
        JOIN products p ON p.id = cp.product_id
        WHERE cp.collection_id = %s
        ORDER BY cp.sort_order, cp.product_id
        """,
        (collection_id,),
    )
    return _format_collection_row(row, cur.fetchall())


def _attach_studio_product_relations(cur, products: list[dict]) -> list[dict]:
    """Пакетно приєднати SKU з залишками, фото та всі колекції без N+1."""
    if not products:
        return []

    # 1. Індексуємо моделі за id для O(1) прив'язки пов'язаних таблиць
    by_prod: dict[int, dict] = {}
    for prod in products:
        prod["variants"] = []
        prod["images"] = []
        prod["primary_image"] = None
        prod["collections"] = []
        prod["collection_ids"] = []
        by_prod[prod["id"]] = prod
    product_ids = list(by_prod.keys())

    # 2. Завантажуємо всі SKU-варіанти одним запитом і додаємо агрегований inventory
    cur.execute(
        """
        SELECT id, product_id, sku, size, color, weight_grams, price, is_active
        FROM product_variants
        WHERE product_id = ANY(%s)
        ORDER BY id
        """,
        (product_ids,),
    )
    by_var: dict[int, dict] = {}
    for var in cur.fetchall():
        var["price"] = money_float(var["price"])
        var["total_stock_qty"] = 0
        var["total_available_qty"] = 0
        var["warehouse_available_qty"] = 0
        by_var[var["id"]] = var
        by_prod[var["product_id"]]["variants"].append(var)

    if by_var:
        cur.execute(
            """
            SELECT inv.variant_id,
                   COALESCE(SUM(inv.stock_qty), 0) AS total_stock_qty,
                   COALESCE(
                       SUM(GREATEST(0, inv.stock_qty - inv.reserved_qty)), 0
                   ) AS total_available_qty,
                   COALESCE(
                       SUM(
                           CASE
                               WHEN l.location_type = 'warehouse'
                               THEN GREATEST(0, inv.stock_qty - inv.reserved_qty)
                               ELSE 0
                           END
                       ),
                       0
                   ) AS warehouse_available_qty
            FROM inventory inv
            JOIN locations l ON l.id = inv.location_id AND l.is_active = TRUE
            WHERE inv.variant_id = ANY(%s)
            GROUP BY inv.variant_id
            """,
            (list(by_var.keys()),),
        )
        for inv_row in cur.fetchall():
            var = by_var[inv_row["variant_id"]]
            var["total_stock_qty"] = int(inv_row["total_stock_qty"])
            var["total_available_qty"] = int(inv_row["total_available_qty"])
            var["warehouse_available_qty"] = int(inv_row["warehouse_available_qty"])

    # 3. Завантажуємо всі фото з product_images і визначаємо primary_image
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

    # 4. Пакетно завантажуємо всі колекції (включно з draft/in_review/archived)
    cur.execute(
        """
        SELECT cp.product_id, c.id, c.code, c.slug, c.title, c.status
        FROM collection_products cp
        JOIN collections c ON c.id = cp.collection_id
        WHERE cp.product_id = ANY(%s)
        ORDER BY c.sort_order, c.id
        """,
        (product_ids,),
    )
    for link in cur.fetchall():
        prod = by_prod[link["product_id"]]
        prod["collections"].append(
            {
                "id": link["id"],
                "code": link["code"],
                "slug": link["slug"],
                "title": link["title"],
                "status": link["status"],
            }
        )
        prod["collection_ids"].append(link["id"])

    return products


def _load_studio_product_by_id(cur, product_id: int) -> dict:
    """Завантажити повну картку однієї моделі Студії за product_id."""
    cur.execute(
        """
        SELECT p.id, p.category_id, p.slug, p.name, p.brand, p.description,
               p.safety_cert, p.status, p.is_active, p.created_by_user_id,
               c.name AS category,
               COALESCE(pc.name, c.name) AS root_category
        FROM products p
        JOIN categories c ON c.id = p.category_id
        LEFT JOIN categories pc ON pc.id = c.parent_id
        WHERE p.id = %s
        """,
        (product_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("Товар не знайдено")
    return _attach_studio_product_relations(cur, [row])[0]


def get_studio_overview() -> dict:
    """Завантажити повний PIM-зріз: усі колекції, товари, категорії та Lookbook."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо всі колекції (включно з draft/in_review/archived) і зв'язки
        cur.execute(
            """
            SELECT id, code, slug, title, subtitle, season, description,
                   cover_image_url, status, release_at, sort_order,
                   created_by_user_id, created_at
            FROM collections
            ORDER BY sort_order, id
            """
        )
        col_rows = cur.fetchall()
        col_links: dict[int, list[dict]] = {row["id"]: [] for row in col_rows}
        if col_rows:
            cur.execute(
                """
                SELECT cp.collection_id, p.id, p.slug, p.status, p.is_active
                FROM collection_products cp
                JOIN products p ON p.id = cp.product_id
                WHERE cp.collection_id = ANY(%s)
                ORDER BY cp.sort_order, cp.product_id
                """,
                (list(col_links.keys()),),
            )
            for link in cur.fetchall():
                col_links[link["collection_id"]].append(link)
        collections = [
            _format_collection_row(row, col_links[row["id"]]) for row in col_rows
        ]

        # 2. Завантажуємо всі моделі всіх PIM-статусів із пакетним збагаченням
        cur.execute(
            """
            SELECT p.id, p.category_id, p.slug, p.name, p.brand, p.description,
                   p.safety_cert, p.status, p.is_active, p.created_by_user_id,
                   c.name AS category,
                   COALESCE(pc.name, c.name) AS root_category
            FROM products p
            JOIN categories c ON c.id = p.category_id
            LEFT JOIN categories pc ON pc.id = c.parent_id
            ORDER BY CASE p.status
                WHEN 'draft' THEN 0
                WHEN 'in_review' THEN 1
                WHEN 'published' THEN 2
                ELSE 3
            END, p.id DESC
            """
        )
        products = _attach_studio_product_relations(cur, cur.fetchall())

        # 3. Завантажуємо категорії для селекторів створення й редагування моделей
        cur.execute(
            """
            SELECT c.id, c.slug, c.name, c.parent_id, p.name AS parent_name
            FROM categories c
            LEFT JOIN categories p ON p.id = c.parent_id
            ORDER BY COALESCE(c.parent_id, c.id), c.id
            """
        )
        categories = cur.fetchall()

        # 4. Завантажуємо всі образи Lookbook із product_ids та slug-ами без N+1
        cur.execute(
            """
            SELECT lb.id, lb.collection_id,
                   c.slug AS collection_slug,
                   c.code AS collection_code,
                   c.title AS collection_title,
                   lb.code, lb.title, lb.subtitle, lb.image_url,
                   lb.sort_order, lb.is_active
            FROM lookbooks lb
            JOIN collections c ON c.id = lb.collection_id
            ORDER BY lb.sort_order, lb.id
            """
        )
        lb_rows = cur.fetchall()
        lb_products: dict[int, list[dict]] = {row["id"]: [] for row in lb_rows}
        lb_subjects: dict[int, list[dict]] = {row["id"]: [] for row in lb_rows}
        if lb_rows:
            lb_ids = list(lb_products.keys())
            cur.execute(
                """
                SELECT lp.lookbook_id, p.id AS product_id, p.slug
                FROM lookbook_products lp
                JOIN products p ON p.id = lp.product_id
                WHERE lp.lookbook_id = ANY(%s)
                ORDER BY lp.sort_order, lp.product_id
                """,
                (lb_ids,),
            )
            for link in cur.fetchall():
                lb_products[link["lookbook_id"]].append(link)
            lb_subjects = _load_subjects_by_lookbook_ids(cur, lb_ids)

        lookbooks = [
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
                "is_active": lb["is_active"],
                "product_ids": [item["product_id"] for item in lb_products[lb["id"]]],
                "slugs": [item["slug"] for item in lb_products[lb["id"]]],
                "subjects": lb_subjects.get(lb["id"], []),
            }
            for lb in lb_rows
        ]

        all_variants = [
            {
                "id": var["id"],
                "sku": var["sku"],
                "product_id": prod["id"],
                "product_name": prod["name"],
                "product_status": prod["status"],
                "size": var["size"],
                "color": var["color"],
                "price": var["price"],
                "is_active": bool(var.get("is_active", True)),
            }
            for prod in products
            for var in prod["variants"]
        ]

        return {
            "collections": collections,
            "products": products,
            "categories": categories,
            "lookbooks": lookbooks,
            "all_variants": all_variants,
        }


def create_collection(actor: dict, req: StudioCollectionCreate) -> dict:
    """Створити нову колекцію в чернетці (status='draft') із прив'язкою автора."""
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Визначаємо наступний sort_order і зберігаємо колекцію в чернетці
            cur.execute(
                """
                INSERT INTO collections (
                    code, slug, title, subtitle, season, description,
                    cover_image_url, status, release_at, sort_order,
                    created_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, 'draft', %s,
                    COALESCE((SELECT MAX(sort_order) FROM collections), 0) + 1,
                    %s
                )
                RETURNING id
                """,
                (
                    req.code,
                    req.slug,
                    req.title,
                    req.subtitle.strip(),
                    req.season.strip(),
                    req.description.strip(),
                    req.cover_image_url,
                    req.release_at,
                    actor["id"],
                ),
            )
            col_id = cur.fetchone()["id"]
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="collection.create",
                entity_type="collection",
                entity_id=col_id,
                before_state=None,
                after_state={"code": req.code, "slug": req.slug, "status": "draft"},
            )

            # 2. Повертаємо повну картку щойно створеної колекції
            return _load_collection_by_id(cur, col_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Колекція з таким кодом або slug уже існує") from err


def update_collection(
    collection_id: int,
    actor: dict,
    req: StudioCollectionUpdate,
) -> dict:
    """Оновити метадані, статус і склад моделей колекції з RBAC-контролем."""
    is_admin = actor.get("role") == "admin"

    # 1. Перевіряємо RBAC до відкриття транзакції для заборонених цільових статусів
    if not is_admin and req.status in ("published", "archived"):
        raise ForbiddenError(
            "Публікувати або архівувати колекції може лише адміністратор"
        )

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 2. Блокуємо рядок колекції FOR UPDATE і перевіряємо захист від виходу з live
        cur.execute(
            """
            SELECT id, title, subtitle, season, description,
                   cover_image_url, status, release_at
            FROM collections
            WHERE id = %s
            FOR UPDATE
            """,
            (collection_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Колекцію не знайдено")

        if not is_admin and existing["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Редагувати опубліковану або архівну колекцію може лише адміністратор"
            )

        # 3. Обчислюємо нові значення й оновлюємо заголовок колекції
        new_title = req.title if req.title is not None else existing["title"]
        new_subtitle = (
            req.subtitle.strip() if req.subtitle is not None else existing["subtitle"]
        )
        new_season = (
            req.season.strip() if req.season is not None else existing["season"]
        )
        new_description = (
            req.description.strip()
            if req.description is not None
            else existing["description"]
        )
        new_cover = (
            req.cover_image_url
            if "cover_image_url" in req.model_fields_set
            else existing["cover_image_url"]
        )
        new_status = req.status if req.status is not None else existing["status"]

        cur.execute(
            """
            UPDATE collections
            SET title = %s,
                subtitle = %s,
                season = %s,
                description = %s,
                cover_image_url = %s,
                status = %s,
                release_at = CASE
                    WHEN %s = 'published' THEN COALESCE(release_at, now())
                    ELSE release_at
                END
            WHERE id = %s
            """,
            (
                new_title,
                new_subtitle,
                new_season,
                new_description,
                new_cover,
                new_status,
                new_status,
                collection_id,
            ),
        )

        # 4. Якщо передано product_ids — атомарно замінюємо склад collection_products
        if req.product_ids is not None:
            if req.product_ids:
                cur.execute(
                    "SELECT id FROM products WHERE id = ANY(%s)",
                    (req.product_ids,),
                )
                found_ids = {row["id"] for row in cur.fetchall()}
                if len(found_ids) != len(req.product_ids):
                    raise NotFoundError("Один або кілька обраних товарів не знайдено")

            cur.execute(
                """
                SELECT product_id, is_featured
                FROM collection_products
                WHERE collection_id = %s
                """,
                (collection_id,),
            )
            featured_by_pid = {
                row["product_id"]: bool(row["is_featured"]) for row in cur.fetchall()
            }

            cur.execute(
                "DELETE FROM collection_products WHERE collection_id = %s",
                (collection_id,),
            )
            for idx, pid in enumerate(req.product_ids, start=1):
                cur.execute(
                    """
                    INSERT INTO collection_products (
                        collection_id, product_id, sort_order, is_featured
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (collection_id, pid, idx, featured_by_pid.get(pid, False)),
                )

        # 5. Фіксуємо мутацію колекції в audit_logs і повертаємо свіжу картку
        col_action = (
            "collection.publish"
            if new_status == "published" and existing["status"] != "published"
            else "collection.archive"
            if new_status == "archived" and existing["status"] != "archived"
            else "collection.update"
        )
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action=col_action,
            entity_type="collection",
            entity_id=collection_id,
            before_state={"title": existing["title"], "status": existing["status"]},
            after_state={"title": new_title, "status": new_status},
        )
        return _load_collection_by_id(cur, collection_id)


def publish_collection(
    collection_id: int,
    actor: dict,
    *,
    publish_products: bool = True,
    publish_creative: bool = False,
) -> tuple[dict, int]:
    """Атомарно опублікувати колекцію й чернеткові моделі та записати outbox-подію."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо колекцію FOR UPDATE та перевіряємо наявність зв'язаних товарів
        cur.execute(
            """
            SELECT id, code, slug, title, status
            FROM collections
            WHERE id = %s
            FOR UPDATE
            """,
            (collection_id,),
        )
        col = cur.fetchone()
        if col is None:
            raise NotFoundError("Колекцію не знайдено")

        cur.execute(
            """
            SELECT p.id, p.slug, p.name, p.status, p.is_active
            FROM collection_products cp
            JOIN products p ON p.id = cp.product_id
            WHERE cp.collection_id = %s
            ORDER BY p.id
            FOR UPDATE OF p
            """,
            (collection_id,),
        )
        linked_products = cur.fetchall()
        if not linked_products:
            raise StoreError(
                "Неможливо опублікувати порожню колекцію: додайте хоча б одну модель"
            )

        # 2. Перевіряємо готовність кожної моделі до публікації (>= 1 SKU та >= 1 фото)
        published_count = 0
        if publish_products:
            to_publish = [
                prod
                for prod in linked_products
                if prod["status"] in ("draft", "in_review")
            ]
            if to_publish:
                target_ids = [prod["id"] for prod in to_publish]
                cur.execute(
                    """
                    SELECT product_id, COUNT(*) AS cnt
                    FROM product_variants
                    WHERE product_id = ANY(%s) AND is_active = TRUE
                    GROUP BY product_id
                    """,
                    (target_ids,),
                )
                var_counts = {
                    row["product_id"]: int(row["cnt"]) for row in cur.fetchall()
                }

                cur.execute(
                    """
                    SELECT product_id, COUNT(*) AS cnt
                    FROM product_images
                    WHERE product_id = ANY(%s)
                    GROUP BY product_id
                    """,
                    (target_ids,),
                )
                img_counts = {
                    row["product_id"]: int(row["cnt"]) for row in cur.fetchall()
                }

                missing_variants = [
                    prod["name"]
                    for prod in to_publish
                    if var_counts.get(prod["id"], 0) < 1
                ]
                if missing_variants:
                    joined = ", ".join(f"«{name}»" for name in missing_variants)
                    raise StoreError(
                        "Неможливо опублікувати колекцію: "
                        f"відсутні SKU-варіанти для {joined}"
                    )

                missing_images = [
                    prod["name"]
                    for prod in to_publish
                    if img_counts.get(prod["id"], 0) < 1
                ]
                if missing_images:
                    joined = ", ".join(f"«{name}»" for name in missing_images)
                    raise StoreError(
                        "Неможливо опублікувати колекцію: "
                        f"відсутні зображення для {joined}"
                    )

                # 3. Переводимо готові моделі draft/in_review у published
                cur.execute(
                    """
                    UPDATE products
                    SET status = 'published', is_active = TRUE
                    WHERE id = ANY(%s)
                    """,
                    (target_ids,),
                )
                published_count = len(target_ids)

        # 4. Переводимо колекцію в published, опційно публікуємо луки/медіа + Outbox
        cur.execute(
            """
            UPDATE collections
            SET status = 'published',
                release_at = COALESCE(release_at, now())
            WHERE id = %s
            """,
            (collection_id,),
        )
        creative_stats: dict[str, int] = {
            "published_looks_count": 0,
            "published_assets_count": 0,
        }
        if publish_creative:
            from repositories.media_repo import publish_collection_creative_in_tx

            creative_stats = publish_collection_creative_in_tx(
                cur, collection_id, int(actor["id"])
            )
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="collection.publish",
            entity_type="collection",
            entity_id=collection_id,
            before_state={"status": col["status"]},
            after_state={
                "status": "published",
                "published_products_count": published_count,
                **creative_stats,
            },
        )
        write_outbox(
            cur,
            "collection",
            collection_id,
            "collection.published",
            {
                "collection_id": collection_id,
                "code": col["code"],
                "slug": col["slug"],
                "title": col["title"],
                "published_products_count": published_count,
                "published_looks_count": creative_stats["published_looks_count"],
                "published_assets_count": creative_stats["published_assets_count"],
                "actor_user_id": actor["id"],
            },
        )

        # 5. Повертаємо оновлену колекцію та кількість опублікованих товарів
        loaded_col = _load_collection_by_id(cur, collection_id)
        if publish_creative:
            loaded_col["published_creative"] = creative_stats
        return loaded_col, published_count


def create_product(actor: dict, req: StudioProductCreate) -> dict:
    """Створити модель у чернетці, SKU, нульовий inventory по всіх локаціях і фото."""
    # 1. Перевіряємо відсутність дублікатів SKU у межах одного запиту
    skus = [var.sku for var in req.variants]
    if len(set(skus)) != len(skus):
        raise ConflictError("У списку варіантів є дублікати SKU")

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 2. Перевіряємо існування категорії та вказаних колекцій
            cur.execute(
                "SELECT id FROM categories WHERE id = %s",
                (req.category_id,),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Обрану категорію не знайдено")

            if req.collection_ids:
                cur.execute(
                    "SELECT id FROM collections WHERE id = ANY(%s)",
                    (req.collection_ids,),
                )
                found_cols = {row["id"] for row in cur.fetchall()}
                if len(found_cols) != len(req.collection_ids):
                    raise NotFoundError("Одну або кілька обраних колекцій не знайдено")

            # 3. Створюємо модель у статусі draft із прив'язкою автора
            cur.execute(
                """
                INSERT INTO products (
                    category_id, slug, name, brand, description,
                    safety_cert, status, created_by_user_id, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'draft', %s, TRUE)
                RETURNING id
                """,
                (
                    req.category_id,
                    req.slug,
                    req.name,
                    req.brand,
                    req.description.strip(),
                    (req.safety_cert or "").strip() or None,
                    actor["id"],
                ),
            )
            product_id = cur.fetchone()["id"]

            # 4. Додаємо SKU-варіанти й ініціалізуємо 0-залишки для всіх локацій
            for var in req.variants:
                unit_price = Decimal(str(var.price)).quantize(Decimal("0.01"))
                cur.execute(
                    """
                    INSERT INTO product_variants (
                        product_id, sku, size, color, weight_grams, price
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        product_id,
                        var.sku,
                        var.size,
                        var.color,
                        var.weight_grams,
                        unit_price,
                    ),
                )
                variant_id = cur.fetchone()["id"]
                cur.execute(
                    """
                    INSERT INTO inventory (
                        location_id, variant_id, stock_qty, reserved_qty
                    )
                    SELECT id, %s, 0, 0 FROM locations
                    ON CONFLICT (location_id, variant_id) DO NOTHING
                    """,
                    (variant_id,),
                )

            # 5. Прив'язуємо модель до колекцій та зберігаємо головне фото
            for col_id in req.collection_ids:
                cur.execute(
                    """
                    INSERT INTO collection_products (
                        collection_id, product_id, sort_order, is_featured
                    )
                    VALUES (
                        %s,
                        %s,
                        COALESCE(
                            (
                                SELECT MAX(sort_order)
                                FROM collection_products
                                WHERE collection_id = %s
                            ),
                            0
                        ) + 1,
                        FALSE
                    )
                    ON CONFLICT (collection_id, product_id) DO NOTHING
                    """,
                    (col_id, product_id, col_id),
                )

            if req.image_url:
                cur.execute(
                    """
                    INSERT INTO product_images (
                        product_id, variant_id, url, sort_order, is_primary
                    )
                    VALUES (%s, NULL, %s, 0, TRUE)
                    """,
                    (product_id, req.image_url),
                )

            # 6. Записуємо аудит створення моделі й повертаємо повну картку
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="product.create",
                entity_type="product",
                entity_id=product_id,
                before_state=None,
                after_state={"slug": req.slug, "name": req.name, "status": "draft"},
            )
            return _load_studio_product_by_id(cur, product_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Товар із таким slug або SKU уже існує") from err


def update_product(
    product_id: int,
    actor: dict,
    req: StudioProductUpdate,
) -> dict:
    """Оновити поля, PIM-статус і колекції моделі з RBAC та валідацією публікації."""
    is_admin = actor.get("role") == "admin"

    # 1. Блокуємо переведення товару в published або archived для не-адміністраторів
    if not is_admin and req.status in ("published", "archived"):
        raise ForbiddenError(
            "Публікувати або архівувати товари може лише адміністратор"
        )

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 2. Блокуємо модель FOR UPDATE і перевіряємо захист від зміни live-статусу
        cur.execute(
            """
            SELECT id, category_id, name, description, safety_cert, status
            FROM products
            WHERE id = %s
            FOR UPDATE
            """,
            (product_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Товар не знайдено")

        if not is_admin and existing["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Редагувати опублікований або архівний товар може лише адміністратор"
            )

        # 3. Перевіряємо категорію й вимоги публікації (>= 1 SKU та >= 1 фото)
        if req.category_id is not None:
            cur.execute(
                "SELECT id FROM categories WHERE id = %s",
                (req.category_id,),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Обрану категорію не знайдено")

        new_name = req.name if req.name is not None else existing["name"]
        new_status = req.status if req.status is not None else existing["status"]
        if req.status == "published":
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM product_variants
                WHERE product_id = %s AND is_active = TRUE
                """,
                (product_id,),
            )
            if cur.fetchone()["cnt"] < 1:
                raise StoreError(
                    f"Неможливо опублікувати «{new_name}»: "
                    "додайте щонайменше один SKU-варіант"
                )
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM product_images WHERE product_id = %s",
                (product_id,),
            )
            if cur.fetchone()["cnt"] < 1:
                raise StoreError(
                    f"Неможливо опублікувати «{new_name}»: "
                    "додайте щонайменше одне зображення"
                )

        # 4. Оновлюємо атрибути товару та синхронізуємо зв'язки з колекціями
        new_cat_id = (
            req.category_id if req.category_id is not None else existing["category_id"]
        )
        new_desc = (
            req.description.strip()
            if req.description is not None
            else existing["description"]
        )
        if "safety_cert" in req.model_fields_set:
            new_cert = (req.safety_cert or "").strip() or None
        else:
            new_cert = existing["safety_cert"]

        cur.execute(
            """
            UPDATE products
            SET category_id = %s,
                name = %s,
                description = %s,
                safety_cert = %s,
                status = %s
            WHERE id = %s
            """,
            (new_cat_id, new_name, new_desc, new_cert, new_status, product_id),
        )

        if req.collection_ids is not None:
            if req.collection_ids:
                cur.execute(
                    "SELECT id FROM collections WHERE id = ANY(%s)",
                    (req.collection_ids,),
                )
                found_cols = {row["id"] for row in cur.fetchall()}
                if len(found_cols) != len(req.collection_ids):
                    raise NotFoundError("Одну або кілька обраних колекцій не знайдено")

                cur.execute(
                    """
                    DELETE FROM collection_products
                    WHERE product_id = %s AND NOT (collection_id = ANY(%s))
                    """,
                    (product_id, req.collection_ids),
                )
                for col_id in req.collection_ids:
                    cur.execute(
                        """
                        INSERT INTO collection_products (
                            collection_id, product_id, sort_order, is_featured
                        )
                        VALUES (
                            %s,
                            %s,
                            COALESCE(
                                (
                                    SELECT MAX(sort_order)
                                    FROM collection_products
                                    WHERE collection_id = %s
                                ),
                                0
                            ) + 1,
                            FALSE
                        )
                        ON CONFLICT (collection_id, product_id) DO NOTHING
                        """,
                        (col_id, product_id, col_id),
                    )
            else:
                cur.execute(
                    "DELETE FROM collection_products WHERE product_id = %s",
                    (product_id,),
                )

        # 5. Записуємо дію в audit_logs і повертаємо свіжу картку оновленої моделі
        prod_action = (
            "product.publish"
            if new_status == "published" and existing["status"] != "published"
            else "product.archive"
            if new_status == "archived" and existing["status"] != "archived"
            else "product.update"
        )
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action=prod_action,
            entity_type="product",
            entity_id=product_id,
            before_state={
                "category_id": existing["category_id"],
                "name": existing["name"],
                "status": existing["status"],
            },
            after_state={
                "category_id": new_cat_id,
                "name": new_name,
                "status": new_status,
            },
        )
        return _load_studio_product_by_id(cur, product_id)


def add_product_variant(
    product_id: int,
    req: StudioVariantCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Додати новий SKU-варіант до моделі та створити 0-залишки по всіх локаціях."""
    is_admin = actor is None or actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо існування батьківської моделі та RBAC на live-товар
            cur.execute(
                "SELECT id, status FROM products WHERE id = %s FOR UPDATE",
                (product_id,),
            )
            product = cur.fetchone()
            if product is None:
                raise NotFoundError("Товар не знайдено")
            if not is_admin and product["status"] in ("published", "archived"):
                raise ForbiddenError(
                    "Додавати SKU до опублікованого або архівного товару "
                    "може лише адміністратор"
                )

            # 2. Зберігаємо SKU-варіант та ініціалізуємо inventory по всіх локаціях
            unit_price = Decimal(str(req.price)).quantize(Decimal("0.01"))
            cur.execute(
                """
                INSERT INTO product_variants (
                    product_id, sku, size, color, weight_grams, price
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, product_id, sku, size, color,
                          weight_grams, price, is_active
                """,
                (
                    product_id,
                    req.sku,
                    req.size,
                    req.color,
                    req.weight_grams,
                    unit_price,
                ),
            )
            variant = cur.fetchone()

            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                SELECT id, %s, 0, 0 FROM locations
                ON CONFLICT (location_id, variant_id) DO NOTHING
                """,
                (variant["id"],),
            )

            # 3. Форматуємо створений SKU і повертаємо його клієнту
            variant["price"] = money_float(variant["price"])
            variant["total_stock_qty"] = 0
            variant["total_available_qty"] = 0
            variant["warehouse_available_qty"] = 0
            return variant
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("SKU-варіант із таким кодом уже існує") from err


def add_product_image(
    product_id: int,
    req: StudioImageCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Додати фото до моделі; при is_primary=True зняти прапорець із попередніх."""
    is_admin = actor is None or actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Перевіряємо існування моделі в таблиці products та RBAC на live-товар
        cur.execute(
            "SELECT id, status FROM products WHERE id = %s FOR UPDATE",
            (product_id,),
        )
        product = cur.fetchone()
        if product is None:
            raise NotFoundError("Товар не знайдено")
        if not is_admin and product["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Додавати фото до опублікованого або архівного товару "
                "може лише адміністратор"
            )

        # 2. Перевіряємо опційні FK media_asset_id та model_id (без 500 ForeignKey)
        if req.media_asset_id is not None:
            cur.execute(
                "SELECT id FROM media_assets WHERE id = %s",
                (req.media_asset_id,),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Медіа-асет не знайдено")
        if req.model_id is not None:
            cur.execute(
                "SELECT id FROM brand_models WHERE id = %s",
                (req.model_id,),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Картку моделі не знайдено")

        # 3. Якщо фото головне — знімаємо is_primary з усіх наявних фото цієї моделі
        if req.is_primary:
            cur.execute(
                "UPDATE product_images SET is_primary = FALSE WHERE product_id = %s",
                (product_id,),
            )

        # 3. Зберігаємо нове зображення з наступним sort_order і повертаємо запис
        cur.execute(
            """
            INSERT INTO product_images (
                product_id, variant_id, url, sort_order, is_primary,
                media_asset_id, image_role, model_id, worn_size_note
            )
            VALUES (
                %s,
                NULL,
                %s,
                COALESCE(
                    (SELECT MAX(sort_order) FROM product_images WHERE product_id = %s),
                    -1
                ) + 1,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            RETURNING id, product_id, variant_id, url, sort_order, is_primary,
                      media_asset_id, image_role, model_id, worn_size_note
            """,
            (
                product_id,
                req.url,
                product_id,
                req.is_primary,
                req.media_asset_id,
                req.image_role,
                req.model_id,
                req.worn_size_note,
            ),
        )
        return cur.fetchone()


def update_product_variant(
    variant_id: int,
    req: StudioVariantUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити ціну, розмір, колір, вагу або активність SKU під FOR UPDATE й RBAC."""
    is_admin = actor is None or actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо SKU FOR UPDATE і перевіряємо статус батьківської моделі
        cur.execute(
            """
            SELECT pv.id, pv.product_id, pv.sku, pv.size, pv.color,
                   pv.weight_grams, pv.price, pv.is_active,
                   p.status AS product_status
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE pv.id = %s
            FOR UPDATE OF pv
            """,
            (variant_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("SKU-варіант не знайдено")

        if not is_admin and existing["product_status"] in ("published", "archived"):
            raise ForbiddenError(
                "Редагувати ціну або параметри SKU опублікованого товару "
                "може лише адміністратор"
            )

        # 2. Обчислюємо оновлені параметри з Decimal-ціною та збереженням is_active
        new_size = req.size if req.size is not None else existing["size"]
        new_color = req.color if req.color is not None else existing["color"]
        new_weight = (
            req.weight_grams
            if req.weight_grams is not None
            else existing["weight_grams"]
        )
        new_price = (
            Decimal(str(req.price)).quantize(Decimal("0.01"))
            if req.price is not None
            else existing["price"]
        )
        new_is_active = (
            req.is_active if req.is_active is not None else existing["is_active"]
        )

        cur.execute(
            """
            UPDATE product_variants
            SET size = %s,
                color = %s,
                weight_grams = %s,
                price = %s,
                is_active = %s
            WHERE id = %s
            RETURNING id, product_id, sku, size, color,
                      weight_grams, price, is_active
            """,
            (new_size, new_color, new_weight, new_price, new_is_active, variant_id),
        )
        variant = cur.fetchone()
        record_audit_log(
            cur,
            actor_user_id=actor["id"] if actor else None,
            actor_role=actor.get("role") if actor else None,
            action="variant.update",
            entity_type="product_variant",
            entity_id=variant_id,
            before_state={
                "size": existing["size"],
                "color": existing["color"],
                "weight_grams": existing["weight_grams"],
                "price": existing["price"],
                "is_active": bool(existing["is_active"]),
            },
            after_state={
                "size": new_size,
                "color": new_color,
                "weight_grams": new_weight,
                "price": new_price,
                "is_active": bool(new_is_active),
            },
        )

        # 3. Підтягуємо агреговані залишки локацій для консистентного JSON Студії
        cur.execute(
            """
            SELECT COALESCE(SUM(inv.stock_qty), 0) AS total_stock_qty,
                   COALESCE(
                       SUM(GREATEST(0, inv.stock_qty - inv.reserved_qty)), 0
                   ) AS total_available_qty,
                   COALESCE(
                       SUM(
                           CASE
                               WHEN l.location_type = 'warehouse'
                               THEN GREATEST(0, inv.stock_qty - inv.reserved_qty)
                               ELSE 0
                           END
                       ),
                       0
                   ) AS warehouse_available_qty
            FROM inventory inv
            JOIN locations l ON l.id = inv.location_id AND l.is_active = TRUE
            WHERE inv.variant_id = %s
            """,
            (variant_id,),
        )
        inv_row = cur.fetchone()
        variant["price"] = money_float(variant["price"])
        variant["total_stock_qty"] = int(inv_row["total_stock_qty"]) if inv_row else 0
        variant["total_available_qty"] = (
            int(inv_row["total_available_qty"]) if inv_row else 0
        )
        variant["warehouse_available_qty"] = (
            int(inv_row["warehouse_available_qty"]) if inv_row else 0
        )
        return variant


def _load_subjects_by_lookbook_ids(
    cur,
    lookbook_ids: list[int],
) -> dict[int, list[dict]]:
    """Пакетно завантажити персонажів і шари Lookbook для Студії без N+1."""
    # 1. Ініціалізуємо контейнер для кожного lookbook_id
    subjects_by_lb: dict[int, list[dict]] = {lid: [] for lid in lookbook_ids}
    if not lookbook_ids:
        return subjects_by_lb

    # 2. Завантажуємо всіх персонажів lookbook_subjects одним пакетним запитом
    cur.execute(
        """
        SELECT id, lookbook_id, code, title, portrait_image_url,
               hotspot_x, hotspot_y, zoom_scale, sort_order,
               model_id, model_look_id, portrait_media_asset_id
        FROM lookbook_subjects
        WHERE lookbook_id = ANY(%s)
        ORDER BY sort_order, id
        """,
        (lookbook_ids,),
    )
    subject_rows = cur.fetchall()
    if not subject_rows:
        return subjects_by_lb

    subject_ids = [int(row["id"]) for row in subject_rows]
    items_by_subject: dict[int, list[dict]] = {sid: [] for sid in subject_ids}

    # 3. Завантажуємо пошарові товари всіх PIM-статусів та головні фото без N+1
    cur.execute(
        """
        SELECT lsi.id, lsi.subject_id, lsi.product_id,
               p.slug AS product_slug,
               p.name AS product_name,
               p.status AS product_status,
               lsi.layer_group, lsi.layer_order, lsi.layer_note
        FROM lookbook_subject_items lsi
        JOIN products p ON p.id = lsi.product_id
        WHERE lsi.subject_id = ANY(%s)
        ORDER BY lsi.layer_order, lsi.id
        """,
        (subject_ids,),
    )
    item_rows = cur.fetchall()
    product_ids = list({int(row["product_id"]) for row in item_rows})

    primary_img_by_prod: dict[int, str] = {}
    if product_ids:
        cur.execute(
            """
            SELECT DISTINCT ON (product_id) product_id, url
            FROM product_images
            WHERE product_id = ANY(%s)
            ORDER BY product_id, is_primary DESC, sort_order, id
            """,
            (product_ids,),
        )
        for img_row in cur.fetchall():
            primary_img_by_prod[int(img_row["product_id"])] = img_row["url"]

    for item in item_rows:
        pid = int(item["product_id"])
        items_by_subject[int(item["subject_id"])].append(
            {
                "id": int(item["id"]),
                "product_id": pid,
                "product_slug": item["product_slug"],
                "product_name": item["product_name"],
                "product_status": item["product_status"],
                "image_url": primary_img_by_prod.get(pid),
                "layer_group": item["layer_group"],
                "layer_order": int(item["layer_order"]),
                "layer_note": item["layer_note"],
            }
        )

    # 4. Збираємо структуру персонажів у порядку sort_order
    for subj in subject_rows:
        sid = int(subj["id"])
        subjects_by_lb[int(subj["lookbook_id"])].append(
            {
                "id": sid,
                "lookbook_id": int(subj["lookbook_id"]),
                "code": subj["code"],
                "title": subj["title"],
                "portrait_image_url": subj["portrait_image_url"],
                "hotspot_x": float(subj["hotspot_x"]),
                "hotspot_y": float(subj["hotspot_y"]),
                "zoom_scale": float(subj["zoom_scale"]),
                "sort_order": int(subj["sort_order"]),
                "model_id": subj["model_id"],
                "model_look_id": subj["model_look_id"],
                "portrait_media_asset_id": subj["portrait_media_asset_id"],
                "items": items_by_subject.get(sid, []),
            }
        )
    return subjects_by_lb


def _load_lookbook_subject_by_id(cur, subject_id: int) -> dict:
    """Завантажити повну картку одного персонажа Lookbook із пошаровими товарами."""
    # 1. Знаходимо lookbook_id для цільового персонажа
    cur.execute(
        "SELECT id, lookbook_id FROM lookbook_subjects WHERE id = %s",
        (subject_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise NotFoundError("Персонажа Lookbook не знайдено")

    # 2. Завантажуємо пакетно персонажів сцени й повертаємо потрібний запис
    subjects = _load_subjects_by_lookbook_ids(cur, [int(row["lookbook_id"])]).get(
        int(row["lookbook_id"]), []
    )
    for subj in subjects:
        if subj["id"] == subject_id:
            return subj
    raise NotFoundError("Персонажа Lookbook не знайдено")


def _load_lookbook_by_id(cur, lookbook_id: int) -> dict:
    """Завантажити повну картку одного образу Lookbook із моделями й персонажами."""
    # 1. Завантажуємо заголовок образу Lookbook разом із даними колекції
    cur.execute(
        """
        SELECT lb.id, lb.collection_id,
               c.slug AS collection_slug,
               c.code AS collection_code,
               c.title AS collection_title,
               lb.code, lb.title, lb.subtitle, lb.image_url,
               lb.media_asset_id, lb.video_asset_id,
               lb.sort_order, lb.is_active
        FROM lookbooks lb
        JOIN collections c ON c.id = lb.collection_id
        WHERE lb.id = %s
        """,
        (lookbook_id,),
    )
    lb = cur.fetchone()
    if lb is None:
        raise NotFoundError("Образ Lookbook не знайдено")

    # 2. Завантажуємо M:N моделі образу й інтерактивних персонажів із шарами
    cur.execute(
        """
        SELECT p.id AS product_id, p.slug
        FROM lookbook_products lp
        JOIN products p ON p.id = lp.product_id
        WHERE lp.lookbook_id = %s
        ORDER BY lp.sort_order, lp.product_id
        """,
        (lookbook_id,),
    )
    linked = cur.fetchall()
    subjects = _load_subjects_by_lookbook_ids(cur, [lookbook_id]).get(lookbook_id, [])
    return {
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
        "media_asset_id": lb["media_asset_id"],
        "video_asset_id": lb["video_asset_id"],
        "sort_order": lb["sort_order"],
        "is_active": lb["is_active"],
        "product_ids": [item["product_id"] for item in linked],
        "slugs": [item["slug"] for item in linked],
        "subjects": subjects,
    }


def create_lookbook(
    req: StudioLookbookCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Створити новий образ Lookbook та зберегти його M:N зв'язки з моделями."""
    is_admin = actor is None or actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо існування колекції, RBAC на live-колекцію та моделі
            cur.execute(
                "SELECT id, status FROM collections WHERE id = %s",
                (req.collection_id,),
            )
            collection = cur.fetchone()
            if collection is None:
                raise NotFoundError("Обрану колекцію не знайдено")
            if not is_admin and collection["status"] in ("published", "archived"):
                raise ForbiddenError(
                    "Додавати образи Lookbook до опублікованої колекції "
                    "може лише адміністратор"
                )

            if req.product_ids:
                cur.execute(
                    "SELECT id FROM products WHERE id = ANY(%s)",
                    (req.product_ids,),
                )
                found_ids = {row["id"] for row in cur.fetchall()}
                if len(found_ids) != len(req.product_ids):
                    raise NotFoundError("Один або кілька обраних товарів не знайдено")

            # 2. Визначаємо sort_order і створюємо запис у таблиці lookbooks
            if "sort_order" in req.model_fields_set:
                sort_order = req.sort_order
            else:
                cur.execute(
                    "SELECT COALESCE(MAX(sort_order), 0) + 1 AS next_ord FROM lookbooks"
                )
                sort_order = int(cur.fetchone()["next_ord"])

            if req.media_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.media_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет Lookbook не знайдено")
            if req.video_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.video_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Відео-асет Lookbook не знайдено")

            cur.execute(
                """
                INSERT INTO lookbooks (
                    collection_id, code, title, subtitle, image_url,
                    media_asset_id, video_asset_id, sort_order, is_active
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    req.collection_id,
                    req.code,
                    req.title,
                    req.subtitle.strip(),
                    req.image_url,
                    req.media_asset_id,
                    req.video_asset_id,
                    sort_order,
                    req.is_active,
                ),
            )
            lookbook_id = cur.fetchone()["id"]

            # 3. Записуємо M:N склад lookbook_products у заданому порядку
            for idx, pid in enumerate(req.product_ids, start=1):
                cur.execute(
                    """
                    INSERT INTO lookbook_products (lookbook_id, product_id, sort_order)
                    VALUES (%s, %s, %s)
                    """,
                    (lookbook_id, pid, idx),
                )

            return _load_lookbook_by_id(cur, lookbook_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Образ Lookbook із таким кодом уже існує") from err


def update_lookbook(
    lookbook_id: int,
    req: StudioLookbookUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити метадані образу Lookbook та атомарно замінити M:N lookbook_products."""
    is_admin = actor is None or actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Блокуємо Lookbook FOR UPDATE і перевіряємо статус його колекції
            cur.execute(
                """
                SELECT lb.id, lb.collection_id, lb.code, lb.title, lb.subtitle,
                       lb.image_url, lb.media_asset_id, lb.video_asset_id,
                       lb.sort_order, lb.is_active,
                       c.status AS collection_status
                FROM lookbooks lb
                JOIN collections c ON c.id = lb.collection_id
                WHERE lb.id = %s
                FOR UPDATE OF lb
                """,
                (lookbook_id,),
            )
            existing = cur.fetchone()
            if existing is None:
                raise NotFoundError("Образ Lookbook не знайдено")

            if not is_admin and existing["collection_status"] in (
                "published",
                "archived",
            ):
                raise ForbiddenError(
                    "Змінювати або вимикати опублікований Lookbook "
                    "може лише адміністратор"
                )

            # 2. Перевіряємо нову колекцію (якщо змінюється) й оновлюємо lookbooks
            if req.collection_id is not None:
                cur.execute(
                    "SELECT id, status FROM collections WHERE id = %s",
                    (req.collection_id,),
                )
                target_col = cur.fetchone()
                if target_col is None:
                    raise NotFoundError("Обрану колекцію не знайдено")
                if not is_admin and target_col["status"] in ("published", "archived"):
                    raise ForbiddenError(
                        "Переносити образ Lookbook в опубліковану колекцію "
                        "може лише адміністратор"
                    )

            new_collection_id = (
                req.collection_id
                if req.collection_id is not None
                else existing["collection_id"]
            )
            new_code = req.code if req.code is not None else existing["code"]
            new_title = req.title if req.title is not None else existing["title"]
            new_subtitle = (
                req.subtitle.strip()
                if req.subtitle is not None
                else existing["subtitle"]
            )
            new_image_url = (
                req.image_url if req.image_url is not None else existing["image_url"]
            )
            new_sort_order = (
                req.sort_order if req.sort_order is not None else existing["sort_order"]
            )
            new_is_active = (
                req.is_active if req.is_active is not None else existing["is_active"]
            )
            lb_fields = req.model_fields_set
            new_media_asset_id = (
                req.media_asset_id
                if "media_asset_id" in lb_fields
                else existing["media_asset_id"]
            )
            new_video_asset_id = (
                req.video_asset_id
                if "video_asset_id" in lb_fields
                else existing["video_asset_id"]
            )
            if new_media_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (new_media_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет Lookbook не знайдено")
            if new_video_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (new_video_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Відео-асет Lookbook не знайдено")

            cur.execute(
                """
                UPDATE lookbooks
                SET collection_id = %s,
                    code = %s,
                    title = %s,
                    subtitle = %s,
                    image_url = %s,
                    media_asset_id = %s,
                    video_asset_id = %s,
                    sort_order = %s,
                    is_active = %s
                WHERE id = %s
                """,
                (
                    new_collection_id,
                    new_code,
                    new_title,
                    new_subtitle,
                    new_image_url,
                    new_media_asset_id,
                    new_video_asset_id,
                    new_sort_order,
                    new_is_active,
                    lookbook_id,
                ),
            )

            # 3. Якщо передано product_ids — оновлюємо M:N склад lookbook_products
            if req.product_ids is not None:
                if req.product_ids:
                    cur.execute(
                        "SELECT id FROM products WHERE id = ANY(%s)",
                        (req.product_ids,),
                    )
                    found_ids = {row["id"] for row in cur.fetchall()}
                    if len(found_ids) != len(req.product_ids):
                        raise NotFoundError(
                            "Один або кілька обраних товарів не знайдено"
                        )

                cur.execute(
                    "DELETE FROM lookbook_products WHERE lookbook_id = %s",
                    (lookbook_id,),
                )
                for idx, pid in enumerate(req.product_ids, start=1):
                    cur.execute(
                        """
                        INSERT INTO lookbook_products (
                            lookbook_id, product_id, sort_order
                        )
                        VALUES (%s, %s, %s)
                        """,
                        (lookbook_id, pid, idx),
                    )

            return _load_lookbook_by_id(cur, lookbook_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Образ Lookbook із таким кодом уже існує") from err


def create_lookbook_subject(
    lookbook_id: int,
    req: StudioLookbookSubjectCreate,
    *,
    actor: dict | None = None,
) -> dict:
    """Створити інтерактивного персонажа Lookbook із хотспотом, шарами й аудитом."""
    is_admin = actor is None or actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Блокуємо батьківський Lookbook FOR UPDATE і перевіряємо RBAC колекції
            cur.execute(
                """
                SELECT lb.id, lb.code, c.status AS collection_status
                FROM lookbooks lb
                JOIN collections c ON c.id = lb.collection_id
                WHERE lb.id = %s
                FOR UPDATE OF lb
                """,
                (lookbook_id,),
            )
            parent_lb = cur.fetchone()
            if parent_lb is None:
                raise NotFoundError("Образ Lookbook не знайдено")
            if not is_admin and parent_lb["collection_status"] in (
                "published",
                "archived",
            ):
                raise ForbiddenError(
                    "Додавати персонажів до опублікованого Lookbook "
                    "може лише адміністратор"
                )

            # 2. Перевіряємо існування всіх товарів у переданих шарах
            if req.items:
                item_pids = [item.product_id for item in req.items]
                cur.execute(
                    "SELECT id FROM products WHERE id = ANY(%s)",
                    (item_pids,),
                )
                found_ids = {int(row["id"]) for row in cur.fetchall()}
                if len(found_ids) != len(item_pids):
                    raise NotFoundError("Один або кілька обраних товарів не знайдено")

            # 3. Визначаємо sort_order і створюємо персонажа в lookbook_subjects
            if "sort_order" in req.model_fields_set:
                sort_order = req.sort_order
            else:
                cur.execute(
                    """
                    SELECT COALESCE(MAX(sort_order), 0) + 1 AS next_ord
                    FROM lookbook_subjects
                    WHERE lookbook_id = %s
                    """,
                    (lookbook_id,),
                )
                sort_order = int(cur.fetchone()["next_ord"])

            if req.model_id is not None:
                cur.execute(
                    "SELECT id FROM brand_models WHERE id = %s",
                    (req.model_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Картку моделі не знайдено")
            if req.model_look_id is not None:
                cur.execute(
                    "SELECT id FROM model_looks WHERE id = %s",
                    (req.model_look_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Фулл-лук моделі не знайдено")
            if req.portrait_media_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.portrait_media_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет портрета не знайдено")

            cur.execute(
                """
                INSERT INTO lookbook_subjects (
                    lookbook_id, code, title, portrait_image_url,
                    hotspot_x, hotspot_y, zoom_scale, sort_order,
                    model_id, model_look_id, portrait_media_asset_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    lookbook_id,
                    req.code,
                    req.title,
                    req.portrait_image_url,
                    req.hotspot_x,
                    req.hotspot_y,
                    req.zoom_scale,
                    sort_order,
                    req.model_id,
                    req.model_look_id,
                    req.portrait_media_asset_id,
                ),
            )
            subject_id = int(cur.fetchone()["id"])

            # 4. Зберігаємо пошарові елементи персонажа у lookbook_subject_items
            for item in req.items:
                cur.execute(
                    """
                    INSERT INTO lookbook_subject_items (
                        subject_id, product_id, layer_group, layer_order, layer_note
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        subject_id,
                        item.product_id,
                        item.layer_group,
                        item.layer_order,
                        item.layer_note,
                    ),
                )

            # 5. Записуємо дію в audit_logs і повертаємо свіжу картку персонажа
            record_audit_log(
                cur,
                actor_user_id=actor["id"] if actor else None,
                actor_role=actor.get("role") if actor else None,
                action="lookbook_subject.create",
                entity_type="lookbook_subject",
                entity_id=subject_id,
                before_state=None,
                after_state={
                    "lookbook_id": lookbook_id,
                    "code": req.code,
                    "title": req.title,
                    "hotspot_x": req.hotspot_x,
                    "hotspot_y": req.hotspot_y,
                    "zoom_scale": req.zoom_scale,
                    "items_count": len(req.items),
                },
            )
            return _load_lookbook_subject_by_id(cur, subject_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Персонаж із таким кодом уже існує в цьому образі Lookbook"
        ) from err


def update_lookbook_subject(
    subject_id: int,
    req: StudioLookbookSubjectUpdate,
    *,
    actor: dict | None = None,
) -> dict:
    """Оновити метадані, хотспот і пошаровий склад персонажа Lookbook під RBAC."""
    is_admin = actor is None or actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Блокуємо персонажа FOR UPDATE і перевіряємо статус колекції
            cur.execute(
                """
                SELECT ls.id, ls.lookbook_id, ls.code, ls.title,
                       ls.portrait_image_url, ls.hotspot_x, ls.hotspot_y,
                       ls.zoom_scale, ls.sort_order,
                       ls.model_id, ls.model_look_id, ls.portrait_media_asset_id,
                       c.status AS collection_status
                FROM lookbook_subjects ls
                JOIN lookbooks lb ON lb.id = ls.lookbook_id
                JOIN collections c ON c.id = lb.collection_id
                WHERE ls.id = %s
                FOR UPDATE OF ls
                """,
                (subject_id,),
            )
            existing = cur.fetchone()
            if existing is None:
                raise NotFoundError("Персонажа Lookbook не знайдено")

            if not is_admin and existing["collection_status"] in (
                "published",
                "archived",
            ):
                raise ForbiddenError(
                    "Редагувати персонажа опублікованого Lookbook "
                    "може лише адміністратор"
                )

            # 2. Обчислюємо нові поля та оновлюємо рядок lookbook_subjects
            new_code = req.code if req.code is not None else existing["code"]
            new_title = req.title if req.title is not None else existing["title"]
            new_portrait = (
                req.portrait_image_url
                if req.portrait_image_url is not None
                else existing["portrait_image_url"]
            )
            new_hx = (
                req.hotspot_x if req.hotspot_x is not None else existing["hotspot_x"]
            )
            new_hy = (
                req.hotspot_y if req.hotspot_y is not None else existing["hotspot_y"]
            )
            new_zoom = (
                req.zoom_scale if req.zoom_scale is not None else existing["zoom_scale"]
            )
            new_sort = (
                req.sort_order if req.sort_order is not None else existing["sort_order"]
            )
            fields = req.model_fields_set
            new_model_id = (
                req.model_id if "model_id" in fields else existing["model_id"]
            )
            new_look_id = (
                req.model_look_id
                if "model_look_id" in fields
                else existing["model_look_id"]
            )
            new_portrait_asset_id = (
                req.portrait_media_asset_id
                if "portrait_media_asset_id" in fields
                else existing["portrait_media_asset_id"]
            )
            if new_model_id is not None:
                cur.execute(
                    "SELECT id FROM brand_models WHERE id = %s",
                    (new_model_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Картку моделі не знайдено")
            if new_look_id is not None:
                cur.execute(
                    "SELECT id FROM model_looks WHERE id = %s",
                    (new_look_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Фулл-лук моделі не знайдено")
            if new_portrait_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (new_portrait_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет портрета не знайдено")

            cur.execute(
                """
                UPDATE lookbook_subjects
                SET code = %s,
                    title = %s,
                    portrait_image_url = %s,
                    hotspot_x = %s,
                    hotspot_y = %s,
                    zoom_scale = %s,
                    sort_order = %s,
                    model_id = %s,
                    model_look_id = %s,
                    portrait_media_asset_id = %s
                WHERE id = %s
                """,
                (
                    new_code,
                    new_title,
                    new_portrait,
                    new_hx,
                    new_hy,
                    new_zoom,
                    new_sort,
                    new_model_id,
                    new_look_id,
                    new_portrait_asset_id,
                    subject_id,
                ),
            )

            # 3. Якщо передано items — атомарно замінюємо склад lookbook_subject_items
            if req.items is not None:
                if req.items:
                    item_pids = [item.product_id for item in req.items]
                    cur.execute(
                        "SELECT id FROM products WHERE id = ANY(%s)",
                        (item_pids,),
                    )
                    found_ids = {int(row["id"]) for row in cur.fetchall()}
                    if len(found_ids) != len(item_pids):
                        raise NotFoundError(
                            "Один або кілька обраних товарів не знайдено"
                        )

                cur.execute(
                    "DELETE FROM lookbook_subject_items WHERE subject_id = %s",
                    (subject_id,),
                )
                for item in req.items:
                    cur.execute(
                        """
                        INSERT INTO lookbook_subject_items (
                            subject_id, product_id, layer_group, layer_order, layer_note
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (
                            subject_id,
                            item.product_id,
                            item.layer_group,
                            item.layer_order,
                            item.layer_note,
                        ),
                    )

            # 4. Фіксуємо мутацію в audit_logs і повертаємо оновленого персонажа
            record_audit_log(
                cur,
                actor_user_id=actor["id"] if actor else None,
                actor_role=actor.get("role") if actor else None,
                action="lookbook_subject.update",
                entity_type="lookbook_subject",
                entity_id=subject_id,
                before_state={
                    "code": existing["code"],
                    "title": existing["title"],
                    "hotspot_x": existing["hotspot_x"],
                    "hotspot_y": existing["hotspot_y"],
                    "zoom_scale": existing["zoom_scale"],
                },
                after_state={
                    "code": new_code,
                    "title": new_title,
                    "hotspot_x": new_hx,
                    "hotspot_y": new_hy,
                    "zoom_scale": new_zoom,
                    "items_replaced": req.items is not None,
                },
            )
            return _load_lookbook_subject_by_id(cur, subject_id)
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Персонаж із таким кодом уже існує в цьому образі Lookbook"
        ) from err


def delete_lookbook_subject(
    subject_id: int,
    *,
    actor: dict | None = None,
) -> dict:
    """Видалити персонажа Lookbook (із каскадом шарів) із перевіркою RBAC й аудитом."""
    is_admin = actor is None or actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо персонажа FOR UPDATE і перевіряємо RBAC батьківської колекції
        cur.execute(
            """
            SELECT ls.id, ls.lookbook_id, ls.code, ls.title,
                   c.status AS collection_status
            FROM lookbook_subjects ls
            JOIN lookbooks lb ON lb.id = ls.lookbook_id
            JOIN collections c ON c.id = lb.collection_id
            WHERE ls.id = %s
            FOR UPDATE OF ls
            """,
            (subject_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Персонажа Lookbook не знайдено")

        if not is_admin and existing["collection_status"] in (
            "published",
            "archived",
        ):
            raise ForbiddenError(
                "Видаляти персонажа опублікованого Lookbook може лише адміністратор"
            )

        # 2. Видаляємо персонажа (ON DELETE CASCADE прибере lookbook_subject_items)
        cur.execute(
            "DELETE FROM lookbook_subjects WHERE id = %s",
            (subject_id,),
        )

        # 3. Записуємо аудит видалення й повертаємо підтвердження
        record_audit_log(
            cur,
            actor_user_id=actor["id"] if actor else None,
            actor_role=actor.get("role") if actor else None,
            action="lookbook_subject.delete",
            entity_type="lookbook_subject",
            entity_id=subject_id,
            before_state={
                "lookbook_id": int(existing["lookbook_id"]),
                "code": existing["code"],
                "title": existing["title"],
            },
            after_state=None,
        )
        return {
            "deleted_subject_id": subject_id,
            "lookbook_id": int(existing["lookbook_id"]),
            "code": existing["code"],
        }
