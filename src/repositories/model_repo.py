"""Репозиторій Карток Моделей, референсів та самостійних фулл-луків (Model Registry)."""

from decimal import Decimal
from typing import Any

import psycopg

from core.exceptions import ConflictError, ForbiddenError, NotFoundError, StoreError
from db.connection import get_connection, money_float
from repositories.audit_repo import record_audit_log
from schemas.creative import (
    BrandModelCreate,
    BrandModelUpdate,
    ModelLookCreate,
    ModelLookItemInput,
    ModelLookUpdate,
    ModelReferenceCreate,
)


def _format_model(
    row: dict[str, Any],
    *,
    include_internal: bool = True,
    include_email: bool = False,
) -> dict[str, Any]:
    """Відформатувати рядок brand_models із приховуванням AI-полів на вітрині."""
    data: dict[str, Any] = {
        "id": int(row["id"]),
        "code": row["code"],
        "slug": row["slug"],
        "display_name": row["display_name"],
        "gender_presentation": row["gender_presentation"],
        "height_cm": row["height_cm"],
        "chest_cm": row["chest_cm"],
        "waist_cm": row["waist_cm"],
        "hips_cm": row["hips_cm"],
        "default_top_size": row["default_top_size"],
        "default_bottom_size": row["default_bottom_size"],
        "default_shoe_size": row["default_shoe_size"],
        "bio": row["bio"],
        "avatar_url": row.get("avatar_url"),
    }
    if include_internal:
        data.update(
            {
                "user_id": row["user_id"],
                "appearance_prompt": row["appearance_prompt"],
                "flow_character_ref": row["flow_character_ref"],
                "avatar_asset_id": row["avatar_asset_id"],
                "is_public": bool(row["is_public"]),
                "is_active": bool(row["is_active"]),
                "created_by_user_id": row["created_by_user_id"],
                "created_at": row["created_at"].isoformat(),
                "updated_at": row["updated_at"].isoformat(),
            }
        )
        if include_email:
            data["user_email"] = row.get("user_email")
    return data


def _load_model_references_map(
    cur: Any,
    model_ids: list[int],
    *,
    only_public: bool = False,
) -> dict[int, list[dict[str, Any]]]:
    """Пакетно завантажити референс-фото моделей без N+1 (з фільтром приватності)."""
    refs_map: dict[int, list[dict[str, Any]]] = {mid: [] for mid in model_ids}
    if not model_ids:
        return refs_map

    cur.execute(
        """
        SELECT mra.id, mra.model_id, mra.media_asset_id, mra.reference_role,
               mra.is_primary, mra.is_public, mra.sort_order, mra.notes,
               mra.created_at,
               ma.code AS asset_code, ma.url, ma.mime_type, ma.status AS asset_status
        FROM model_reference_assets mra
        JOIN media_assets ma ON ma.id = mra.media_asset_id
        WHERE mra.model_id = ANY(%s)
          AND (
              %s = FALSE
              OR (
                  mra.is_public = TRUE
                  AND ma.is_public = TRUE
                  AND ma.status = 'published'
                  AND NOT starts_with(ma.url, 'private://')
              )
          )
        ORDER BY mra.is_primary DESC, mra.sort_order, mra.id
        """,
        (model_ids, only_public),
    )
    for row in cur.fetchall():
        ref_item: dict[str, Any] = {
            "id": int(row["id"]),
            "media_asset_id": int(row["media_asset_id"]),
            "asset_code": row["asset_code"],
            "reference_role": row["reference_role"],
            "url": row["url"],
            "mime_type": row["mime_type"],
            "is_primary": bool(row["is_primary"]),
            "is_public": bool(row["is_public"]),
            "sort_order": int(row["sort_order"]),
            "notes": row["notes"],
        }
        if not only_public:
            ref_item["asset_status"] = row["asset_status"]
            ref_item["created_at"] = row["created_at"].isoformat()
        refs_map[int(row["model_id"])].append(ref_item)
    return refs_map


def _load_look_items_map(
    cur: Any,
    look_ids: list[int],
    *,
    only_published_products: bool = False,
) -> dict[int, list[dict[str, Any]]]:
    """Пакетно завантажити пошаровий перелік шмоток фулл-луків із цінами й SKU."""
    items_map: dict[int, list[dict[str, Any]]] = {lid: [] for lid in look_ids}
    if not look_ids:
        return items_map

    cur.execute(
        """
        SELECT mli.id, mli.model_look_id, mli.product_id, mli.variant_id,
               mli.layer_group, mli.layer_order, mli.worn_size_note, mli.layer_note,
               mli.is_visible_on_photo,
               p.slug AS product_slug, p.name AS product_name,
               p.status AS product_status,
               pv.sku AS variant_sku, pv.size AS variant_size, pv.color AS variant_color
        FROM model_look_items mli
        JOIN products p ON p.id = mli.product_id
        LEFT JOIN product_variants pv ON pv.id = mli.variant_id
        WHERE mli.model_look_id = ANY(%s)
          AND (
              %s = FALSE
              OR (p.status = 'published' AND p.is_active = TRUE)
          )
        ORDER BY mli.layer_order, mli.id
        """,
        (look_ids, only_published_products),
    )
    item_rows = cur.fetchall()
    product_ids = list({int(row["product_id"]) for row in item_rows})

    primary_img: dict[int, str] = {}
    vars_by_prod: dict[int, list[dict[str, Any]]] = {pid: [] for pid in product_ids}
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
        for img in cur.fetchall():
            primary_img[int(img["product_id"])] = img["url"]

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
            vars_by_prod[int(var_row["product_id"])].append(var_row)

    price_by_prod: dict[int, float] = {}
    fmt_vars_by_prod: dict[int, list[dict[str, Any]]] = {}
    for pid in product_ids:
        pvars = vars_by_prod.get(pid, [])
        if pvars:
            base_dec = min(Decimal(str(v["price"])) for v in pvars)
            price_by_prod[pid] = money_float(base_dec)
            fmt_vars_by_prod[pid] = [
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
                for v in pvars
            ]
        else:
            price_by_prod[pid] = 0.0
            fmt_vars_by_prod[pid] = []

    for row in item_rows:
        pid = int(row["product_id"])
        items_map[int(row["model_look_id"])].append(
            {
                "id": int(row["id"]),
                "product_id": pid,
                "product_slug": row["product_slug"],
                "product_name": row["product_name"],
                "product_status": row["product_status"],
                "variant_id": row["variant_id"],
                "variant_sku": row["variant_sku"],
                "variant_size": row["variant_size"],
                "variant_color": row["variant_color"],
                "price": price_by_prod.get(pid, 0.0),
                "image_url": primary_img.get(pid),
                "layer_group": row["layer_group"],
                "layer_order": int(row["layer_order"]),
                "worn_size_note": row["worn_size_note"],
                "layer_note": row["layer_note"],
                "is_visible_on_photo": bool(row["is_visible_on_photo"]),
                "variants": [dict(v) for v in fmt_vars_by_prod.get(pid, [])],
            }
        )
    return items_map


def _load_linked_scenes_map(
    cur: Any,
    look_ids: list[int],
    *,
    only_published: bool = False,
) -> dict[int, list[dict[str, Any]]]:
    """Пакетно завантажити дизайнерські сцени Lookbook, що посилаються на фулл-лук."""
    scenes_map: dict[int, list[dict[str, Any]]] = {lid: [] for lid in look_ids}
    if not look_ids:
        return scenes_map

    cur.execute(
        """
        SELECT ls.model_look_id, lb.id AS lookbook_id, lb.code, lb.title,
               lb.subtitle, lb.image_url, ls.code AS subject_code,
               ls.hotspot_x, ls.hotspot_y, ls.zoom_scale,
               va.url AS video_url
        FROM lookbook_subjects ls
        JOIN lookbooks lb ON lb.id = ls.lookbook_id
        JOIN collections c ON c.id = lb.collection_id
        LEFT JOIN media_assets va
            ON va.id = lb.video_asset_id
            AND (
                %s = FALSE
                OR (
                    va.is_public = TRUE
                    AND va.status = 'published'
                    AND NOT starts_with(va.url, 'private://')
                )
            )
        WHERE ls.model_look_id = ANY(%s)
          AND (
              %s = FALSE
              OR (lb.is_active = TRUE AND c.status = 'published')
          )
        ORDER BY lb.sort_order, lb.id
        """,
        (only_published, look_ids, only_published),
    )
    for row in cur.fetchall():
        scenes_map[int(row["model_look_id"])].append(
            {
                "lookbook_id": int(row["lookbook_id"]),
                "code": row["code"],
                "title": row["title"],
                "subtitle": row["subtitle"],
                "image_url": row["image_url"],
                "video_url": row["video_url"],
                "subject_code": row["subject_code"],
                "hotspot_x": float(row["hotspot_x"]),
                "hotspot_y": float(row["hotspot_y"]),
                "zoom_scale": float(row["zoom_scale"]),
            }
        )
    return scenes_map


def _format_look(
    row: dict[str, Any],
    *,
    items: list[dict[str, Any]],
    editorial_scenes: list[dict[str, Any]],
    include_internal: bool = True,
) -> dict[str, Any]:
    """Відформатувати рядок model_looks із моделлю, фото, шмотками та сценами."""
    data: dict[str, Any] = {
        "id": int(row["id"]),
        "code": row["code"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "collection_id": row["collection_id"],
        "collection_code": row.get("collection_code"),
        "collection_slug": row.get("collection_slug"),
        "collection_title": row.get("collection_title"),
        "full_look_image_url": row.get("full_look_image_url"),
        "sort_order": int(row["sort_order"]),
        "model": {
            "id": int(row["model_id"]),
            "code": row["model_code"],
            "slug": row["model_slug"],
            "display_name": row["model_display_name"],
            "height_cm": row["model_height_cm"],
            "default_top_size": row["model_default_top_size"],
            "default_bottom_size": row["model_default_bottom_size"],
        },
        "items": items,
        "editorial_scenes": editorial_scenes,
    }
    if include_internal:
        data.update(
            {
                "full_look_asset_id": row["full_look_asset_id"],
                "status": row["status"],
                "styling_notes": row["styling_notes"],
                "created_by_user_id": row["created_by_user_id"],
                "created_at": row["created_at"].isoformat(),
                "updated_at": row["updated_at"].isoformat(),
            }
        )
    return data


def _validate_look_items_in_tx(cur: Any, items: list[ModelLookItemInput]) -> None:
    """Перевірити існування всіх товарів та належність variant_id своєму product_id."""
    if not items:
        return
    pids = [item.product_id for item in items]
    cur.execute("SELECT id FROM products WHERE id = ANY(%s)", (pids,))
    found_pids = {int(r["id"]) for r in cur.fetchall()}
    if len(found_pids) != len(pids):
        raise NotFoundError("Один або кілька товарів у складі фулл-лука не знайдено")

    var_pairs = [
        (item.variant_id, item.product_id)
        for item in items
        if item.variant_id is not None
    ]
    if var_pairs:
        vids = [vid for vid, _ in var_pairs]
        cur.execute(
            "SELECT id, product_id FROM product_variants WHERE id = ANY(%s)",
            (vids,),
        )
        prod_by_var = {int(r["id"]): int(r["product_id"]) for r in cur.fetchall()}
        for vid, expected_pid in var_pairs:
            actual_pid = prod_by_var.get(vid)
            if actual_pid is None:
                raise NotFoundError(f"SKU-варіант #{vid} не знайдено")
            if actual_pid != expected_pid:
                raise StoreError(
                    f"SKU-варіант #{vid} не належить товару #{expected_pid}"
                )


def list_brand_models(
    *,
    only_active: bool = False,
    include_email: bool = False,
) -> list[dict[str, Any]]:
    """Завантажити всі картки моделей бренду для Creative Studio із референсами."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bm.*,
                   u.email AS user_email,
                   av.url AS avatar_url,
                   COUNT(DISTINCT ml.id) AS looks_count
            FROM brand_models bm
            LEFT JOIN users u ON u.id = bm.user_id
            LEFT JOIN media_assets av ON av.id = bm.avatar_asset_id
            LEFT JOIN model_looks ml ON ml.model_id = bm.id
            WHERE (%s = FALSE OR bm.is_active = TRUE)
            GROUP BY bm.id, u.email, av.url
            ORDER BY bm.id ASC
            """,
            (only_active,),
        )
        rows = cur.fetchall()
        model_ids = [int(r["id"]) for r in rows]
        refs_map = _load_model_references_map(cur, model_ids, only_public=False)

        result: list[dict[str, Any]] = []
        for row in rows:
            item = _format_model(
                row,
                include_internal=True,
                include_email=include_email,
            )
            item["looks_count"] = int(row["looks_count"])
            item["references"] = refs_map.get(item["id"], [])
            result.append(item)
        return result


def get_brand_model_by_id(
    model_id: int,
    *,
    include_email: bool = False,
) -> dict[str, Any] | None:
    """Завантажити повну картку моделі за ID із референсами та фулл-луками."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bm.*, u.email AS user_email, av.url AS avatar_url
            FROM brand_models bm
            LEFT JOIN users u ON u.id = bm.user_id
            LEFT JOIN media_assets av ON av.id = bm.avatar_asset_id
            WHERE bm.id = %s
            """,
            (model_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        mid = int(row["id"])
        refs_map = _load_model_references_map(cur, [mid], only_public=False)
        looks = _list_looks_in_cursor(cur, model_id=mid, include_internal=True)
        item = _format_model(
            row,
            include_internal=True,
            include_email=include_email,
        )
        item["references"] = refs_map.get(mid, [])
        item["looks"] = looks
        return item


def get_brand_model_by_user_id(user_id: int) -> dict[str, Any] | None:
    """IDOR-безпечно завантажити особисту картку моделі поточного користувача."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bm.*, u.email AS user_email, av.url AS avatar_url
            FROM brand_models bm
            LEFT JOIN users u ON u.id = bm.user_id
            LEFT JOIN media_assets av ON av.id = bm.avatar_asset_id
            WHERE bm.user_id = %s AND bm.is_active = TRUE
            """,
            (user_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        mid = int(row["id"])
        refs_map = _load_model_references_map(cur, [mid], only_public=False)
        looks = _list_looks_in_cursor(cur, model_id=mid, include_internal=True)
        item = _format_model(row, include_internal=True, include_email=True)
        item["references"] = refs_map.get(mid, [])
        item["looks"] = looks
        return item


def create_brand_model(
    actor: dict[str, Any],
    req: BrandModelCreate,
) -> dict[str, Any]:
    """Створити нову картку моделі бренду та записати дію в аудит."""
    is_admin = actor.get("role") == "admin"
    if req.user_id is not None and not is_admin:
        raise ForbiddenError(
            "Прив'язувати акаунт користувача до картки моделі може лише адміністратор"
        )
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            if req.user_id is not None:
                cur.execute("SELECT id FROM users WHERE id = %s", (req.user_id,))
                if cur.fetchone() is None:
                    raise NotFoundError("Користувача для прив'язки моделі не знайдено")
            if req.avatar_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.avatar_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет для аватара не знайдено")

            cur.execute(
                """
                INSERT INTO brand_models (
                    code, slug, display_name, user_id, gender_presentation,
                    height_cm, chest_cm, waist_cm, hips_cm,
                    default_top_size, default_bottom_size, default_shoe_size,
                    appearance_prompt, flow_character_ref, bio, avatar_asset_id,
                    is_public, is_active, created_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    req.code,
                    req.slug,
                    req.display_name,
                    req.user_id,
                    req.gender_presentation,
                    req.height_cm,
                    req.chest_cm,
                    req.waist_cm,
                    req.hips_cm,
                    req.default_top_size,
                    req.default_bottom_size,
                    req.default_shoe_size,
                    req.appearance_prompt,
                    req.flow_character_ref,
                    req.bio,
                    req.avatar_asset_id,
                    req.is_public,
                    req.is_active,
                    actor["id"],
                ),
            )
            model_id = int(cur.fetchone()["id"])
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="brand_model.create",
                entity_type="brand_model",
                entity_id=model_id,
                before_state=None,
                after_state={
                    "code": req.code,
                    "slug": req.slug,
                    "display_name": req.display_name,
                },
            )
        model = get_brand_model_by_id(model_id, include_email=is_admin)
        if model is None:
            raise NotFoundError("Картку моделі не знайдено після створення")
        return model
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Модель із таким кодом, slug або user_id уже існує"
        ) from err


def update_brand_model(
    model_id: int,
    actor: dict[str, Any],
    req: BrandModelUpdate,
) -> dict[str, Any]:
    """Оновити параметри, розміри, AI-профіль або видимість картки моделі."""
    is_admin = actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM brand_models WHERE id = %s FOR UPDATE",
                (model_id,),
            )
            existing = cur.fetchone()
            if existing is None:
                raise NotFoundError("Картку моделі не знайдено")

            fields = req.model_fields_set
            new_user_id = req.user_id if "user_id" in fields else existing["user_id"]
            if (
                "user_id" in fields
                and new_user_id != existing["user_id"]
                and not is_admin
            ):
                raise ForbiddenError(
                    "Змінювати прив'язку user_id картки моделі може лише адміністратор"
                )
            if new_user_id is not None:
                cur.execute("SELECT id FROM users WHERE id = %s", (new_user_id,))
                if cur.fetchone() is None:
                    raise NotFoundError("Користувача не знайдено")

            new_avatar_id = (
                req.avatar_asset_id
                if "avatar_asset_id" in fields
                else existing["avatar_asset_id"]
            )
            if new_avatar_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (new_avatar_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет аватара не знайдено")

            cur.execute(
                """
                UPDATE brand_models
                SET display_name = %s,
                    user_id = %s,
                    gender_presentation = %s,
                    height_cm = %s,
                    chest_cm = %s,
                    waist_cm = %s,
                    hips_cm = %s,
                    default_top_size = %s,
                    default_bottom_size = %s,
                    default_shoe_size = %s,
                    appearance_prompt = %s,
                    flow_character_ref = %s,
                    bio = %s,
                    avatar_asset_id = %s,
                    is_public = %s,
                    is_active = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    req.display_name
                    if "display_name" in fields and req.display_name is not None
                    else existing["display_name"],
                    new_user_id,
                    req.gender_presentation
                    if "gender_presentation" in fields
                    and req.gender_presentation is not None
                    else existing["gender_presentation"],
                    req.height_cm if "height_cm" in fields else existing["height_cm"],
                    req.chest_cm if "chest_cm" in fields else existing["chest_cm"],
                    req.waist_cm if "waist_cm" in fields else existing["waist_cm"],
                    req.hips_cm if "hips_cm" in fields else existing["hips_cm"],
                    req.default_top_size
                    if "default_top_size" in fields and req.default_top_size is not None
                    else existing["default_top_size"],
                    req.default_bottom_size
                    if "default_bottom_size" in fields
                    and req.default_bottom_size is not None
                    else existing["default_bottom_size"],
                    req.default_shoe_size
                    if "default_shoe_size" in fields
                    and req.default_shoe_size is not None
                    else existing["default_shoe_size"],
                    req.appearance_prompt
                    if "appearance_prompt" in fields
                    and req.appearance_prompt is not None
                    else existing["appearance_prompt"],
                    req.flow_character_ref
                    if "flow_character_ref" in fields
                    else existing["flow_character_ref"],
                    req.bio
                    if "bio" in fields and req.bio is not None
                    else existing["bio"],
                    new_avatar_id,
                    req.is_public
                    if "is_public" in fields and req.is_public is not None
                    else existing["is_public"],
                    req.is_active
                    if "is_active" in fields and req.is_active is not None
                    else existing["is_active"],
                    model_id,
                ),
            )
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="brand_model.update",
                entity_type="brand_model",
                entity_id=model_id,
                before_state={
                    "display_name": existing["display_name"],
                    "height_cm": existing["height_cm"],
                    "is_public": bool(existing["is_public"]),
                },
                after_state={
                    "display_name": req.display_name or existing["display_name"],
                    "height_cm": (
                        req.height_cm
                        if "height_cm" in fields
                        else existing["height_cm"]
                    ),
                    "is_public": (
                        req.is_public
                        if "is_public" in fields and req.is_public is not None
                        else bool(existing["is_public"])
                    ),
                },
            )
        updated = get_brand_model_by_id(model_id, include_email=is_admin)
        if updated is None:
            raise NotFoundError("Картку моделі не знайдено")
        return updated
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Цей користувач уже прив'язаний до іншої картки моделі"
        ) from err


def add_model_reference(
    model_id: int,
    actor: dict[str, Any],
    req: ModelReferenceCreate,
) -> dict[str, Any]:
    """Прикріпити референс-фото до картки моделі (за замовчуванням is_public=False)."""
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT id FROM brand_models WHERE id = %s", (model_id,))
            if cur.fetchone() is None:
                raise NotFoundError("Картку моделі не знайдено")
            cur.execute(
                """
                SELECT id, code, url, mime_type, status
                FROM media_assets
                WHERE id = %s
                """,
                (req.media_asset_id,),
            )
            asset = cur.fetchone()
            if asset is None:
                raise NotFoundError("Медіа-асет референсу не знайдено")

            if req.is_primary:
                cur.execute(
                    """
                    UPDATE model_reference_assets
                    SET is_primary = FALSE
                    WHERE model_id = %s AND reference_role = %s
                    """,
                    (model_id, req.reference_role),
                )

            cur.execute(
                """
                INSERT INTO model_reference_assets (
                    model_id, media_asset_id, reference_role,
                    is_primary, is_public, sort_order, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, created_at
                """,
                (
                    model_id,
                    req.media_asset_id,
                    req.reference_role,
                    req.is_primary,
                    req.is_public,
                    req.sort_order,
                    req.notes,
                ),
            )
            saved = cur.fetchone()
            ref_id = int(saved["id"])
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="model_reference.create",
                entity_type="brand_model",
                entity_id=model_id,
                before_state=None,
                after_state={
                    "ref_id": ref_id,
                    "media_asset_id": req.media_asset_id,
                    "reference_role": req.reference_role,
                    "is_public": req.is_public,
                },
            )
            return {
                "id": ref_id,
                "model_id": model_id,
                "media_asset_id": req.media_asset_id,
                "asset_code": asset["code"],
                "reference_role": req.reference_role,
                "url": asset["url"],
                "mime_type": asset["mime_type"],
                "asset_status": asset["status"],
                "is_primary": req.is_primary,
                "is_public": req.is_public,
                "sort_order": req.sort_order,
                "notes": req.notes,
                "created_at": saved["created_at"].isoformat(),
            }
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Цей медіа-асет уже прикріплений як референс цієї моделі"
        ) from err


def delete_model_reference(
    model_id: int,
    ref_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Відв'язати референс-фото від картки моделі та записати дію в аудит."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM model_reference_assets
            WHERE id = %s AND model_id = %s
            RETURNING id, media_asset_id, reference_role
            """,
            (ref_id, model_id),
        )
        deleted = cur.fetchone()
        if deleted is None:
            raise NotFoundError("Референс моделі не знайдено")
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="model_reference.delete",
            entity_type="brand_model",
            entity_id=model_id,
            before_state={
                "ref_id": ref_id,
                "media_asset_id": int(deleted["media_asset_id"]),
                "reference_role": deleted["reference_role"],
            },
            after_state=None,
        )
        return {"deleted_reference_id": ref_id, "model_id": model_id}


def _list_looks_in_cursor(
    cur: Any,
    *,
    model_id: int | None = None,
    collection_id: int | None = None,
    status: str | None = None,
    only_published: bool = False,
    include_internal: bool = True,
) -> list[dict[str, Any]]:
    """Завантажити список фулл-луків моделей із шмотками й сценами на курсорі."""
    cur.execute(
        """
        SELECT ml.*,
               bm.code AS model_code,
               bm.slug AS model_slug,
               bm.display_name AS model_display_name,
               bm.height_cm AS model_height_cm,
               bm.default_top_size AS model_default_top_size,
               bm.default_bottom_size AS model_default_bottom_size,
               c.code AS collection_code,
               c.slug AS collection_slug,
               c.title AS collection_title,
               ma.url AS full_look_image_url
        FROM model_looks ml
        JOIN brand_models bm ON bm.id = ml.model_id
        LEFT JOIN collections c
            ON c.id = ml.collection_id
            AND (%s = FALSE OR c.status = 'published')
        LEFT JOIN media_assets ma ON ma.id = ml.full_look_asset_id
        WHERE (%s::bigint IS NULL OR ml.model_id = %s)
          AND (%s::bigint IS NULL OR ml.collection_id = %s)
          AND (%s::text IS NULL OR ml.status = %s)
          AND (
              %s = FALSE
              OR (
                  ml.status = 'published'
                  AND bm.is_public = TRUE
                  AND bm.is_active = TRUE
                  AND ml.full_look_asset_id IS NOT NULL
                  AND ma.is_public = TRUE
                  AND ma.status = 'published'
                  AND NOT starts_with(ma.url, 'private://')
              )
          )
        ORDER BY ml.sort_order, ml.id
        """,
        (
            only_published,
            model_id,
            model_id,
            collection_id,
            collection_id,
            status,
            status,
            only_published,
        ),
    )
    rows = cur.fetchall()
    look_ids = [int(r["id"]) for r in rows]
    items_map = _load_look_items_map(
        cur, look_ids, only_published_products=only_published
    )
    scenes_map = _load_linked_scenes_map(cur, look_ids, only_published=only_published)
    return [
        _format_look(
            row,
            items=items_map.get(int(row["id"]), []),
            editorial_scenes=scenes_map.get(int(row["id"]), []),
            include_internal=include_internal,
        )
        for row in rows
    ]


def list_model_looks(
    *,
    model_id: int | None = None,
    collection_id: int | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """Завантажити фулл-луки моделей для Creative Studio з фільтрами."""
    with get_connection() as conn, conn.cursor() as cur:
        return _list_looks_in_cursor(
            cur,
            model_id=model_id,
            collection_id=collection_id,
            status=status,
            only_published=False,
            include_internal=True,
        )


def get_model_look_by_id(look_id: int) -> dict[str, Any] | None:
    """Завантажити повну картку фулл-лука моделі за ID для Creative Studio."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT ml.*,
                   bm.code AS model_code,
                   bm.slug AS model_slug,
                   bm.display_name AS model_display_name,
                   bm.height_cm AS model_height_cm,
                   bm.default_top_size AS model_default_top_size,
                   bm.default_bottom_size AS model_default_bottom_size,
                   c.code AS collection_code,
                   c.slug AS collection_slug,
                   c.title AS collection_title,
                   ma.url AS full_look_image_url
            FROM model_looks ml
            JOIN brand_models bm ON bm.id = ml.model_id
            LEFT JOIN collections c ON c.id = ml.collection_id
            LEFT JOIN media_assets ma ON ma.id = ml.full_look_asset_id
            WHERE ml.id = %s
            """,
            (look_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        lid = int(row["id"])
        items_map = _load_look_items_map(cur, [lid], only_published_products=False)
        scenes_map = _load_linked_scenes_map(cur, [lid], only_published=False)
        return _format_look(
            row,
            items=items_map.get(lid, []),
            editorial_scenes=scenes_map.get(lid, []),
            include_internal=True,
        )


def create_model_look(
    actor: dict[str, Any],
    req: ModelLookCreate,
) -> dict[str, Any]:
    """Створити самостійний фулл-лук моделі з переліком шмоток і розмірами."""
    is_admin = actor.get("role") == "admin"
    if not is_admin and req.status == "published":
        raise ForbiddenError(
            "Створювати фулл-лук одразу в статусі published може лише адміністратор"
        )
    if req.status == "published" and req.full_look_asset_id is None:
        raise StoreError(
            "Неможливо опублікувати фулл-лук без фото (full_look_asset_id)"
        )

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо існування моделі, колекції, фото та шмоток
            cur.execute("SELECT id FROM brand_models WHERE id = %s", (req.model_id,))
            if cur.fetchone() is None:
                raise NotFoundError("Картку моделі не знайдено")
            if req.collection_id is not None:
                cur.execute(
                    "SELECT id FROM collections WHERE id = %s",
                    (req.collection_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Колекцію не знайдено")
            if req.full_look_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.full_look_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Медіа-асет фулл-лука не знайдено")

            _validate_look_items_in_tx(cur, req.items)

            # 2. Зберігаємо фулл-лук і всі позиції одягу в одній транзакції
            cur.execute(
                """
                INSERT INTO model_looks (
                    code, title, subtitle, model_id, collection_id,
                    full_look_asset_id, status, styling_notes, sort_order,
                    created_by_user_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    req.code,
                    req.title,
                    req.subtitle,
                    req.model_id,
                    req.collection_id,
                    req.full_look_asset_id,
                    req.status,
                    req.styling_notes,
                    req.sort_order,
                    actor["id"],
                ),
            )
            look_id = int(cur.fetchone()["id"])

            for item in req.items:
                cur.execute(
                    """
                    INSERT INTO model_look_items (
                        model_look_id, product_id, variant_id,
                        layer_group, layer_order, worn_size_note, layer_note,
                        is_visible_on_photo
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        look_id,
                        item.product_id,
                        item.variant_id,
                        item.layer_group,
                        item.layer_order,
                        item.worn_size_note,
                        item.layer_note,
                        item.is_visible_on_photo,
                    ),
                )

            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="model_look.create",
                entity_type="model_look",
                entity_id=look_id,
                before_state=None,
                after_state={
                    "code": req.code,
                    "model_id": req.model_id,
                    "status": req.status,
                    "items_count": len(req.items),
                },
            )
        saved = get_model_look_by_id(look_id)
        if saved is None:
            raise NotFoundError("Фулл-лук не знайдено після створення")
        return saved
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Фулл-лук із таким кодом уже існує") from err


def update_model_look(
    look_id: int,
    actor: dict[str, Any],
    req: ModelLookUpdate,
) -> dict[str, Any]:
    """Оновити фулл-лук моделі, його фото, статус та склад шмоток під RBAC."""
    is_admin = actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо фулл-лук FOR UPDATE і перевіряємо RBAC
        cur.execute("SELECT * FROM model_looks WHERE id = %s FOR UPDATE", (look_id,))
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Фулл-лук моделі не знайдено")
        if not is_admin and existing["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Редагувати опублікований або архівний фулл-лук може лише адміністратор"
            )
        if not is_admin and req.status == "published":
            raise ForbiddenError(
                "Переводити фулл-лук у published може лише адміністратор"
            )

        fields = req.model_fields_set
        new_model_id = (
            req.model_id
            if "model_id" in fields and req.model_id is not None
            else existing["model_id"]
        )
        new_col_id = (
            req.collection_id
            if "collection_id" in fields
            else existing["collection_id"]
        )
        new_asset_id = (
            req.full_look_asset_id
            if "full_look_asset_id" in fields
            else existing["full_look_asset_id"]
        )
        new_status = (
            req.status
            if "status" in fields and req.status is not None
            else existing["status"]
        )
        if new_status == "published" and new_asset_id is None:
            raise StoreError(
                "Неможливо опублікувати фулл-лук без фото (full_look_asset_id)"
            )

        if "model_id" in fields and req.model_id is not None:
            cur.execute("SELECT id FROM brand_models WHERE id = %s", (new_model_id,))
            if cur.fetchone() is None:
                raise NotFoundError("Картку моделі не знайдено")
        if new_col_id is not None:
            cur.execute("SELECT id FROM collections WHERE id = %s", (new_col_id,))
            if cur.fetchone() is None:
                raise NotFoundError("Колекцію не знайдено")
        if new_asset_id is not None:
            cur.execute("SELECT id FROM media_assets WHERE id = %s", (new_asset_id,))
            if cur.fetchone() is None:
                raise NotFoundError("Медіа-асет фулл-лука не знайдено")

        # 2. Оновлюємо заголовок, фото, статус і за потреби замінюємо model_look_items
        cur.execute(
            """
            UPDATE model_looks
            SET title = %s,
                subtitle = %s,
                model_id = %s,
                collection_id = %s,
                full_look_asset_id = %s,
                status = %s,
                styling_notes = %s,
                sort_order = %s,
                updated_at = now()
            WHERE id = %s
            """,
            (
                req.title
                if "title" in fields and req.title is not None
                else existing["title"],
                req.subtitle
                if "subtitle" in fields and req.subtitle is not None
                else existing["subtitle"],
                new_model_id,
                new_col_id,
                new_asset_id,
                new_status,
                req.styling_notes
                if "styling_notes" in fields and req.styling_notes is not None
                else existing["styling_notes"],
                req.sort_order
                if "sort_order" in fields and req.sort_order is not None
                else existing["sort_order"],
                look_id,
            ),
        )

        if "items" in fields and req.items is not None:
            _validate_look_items_in_tx(cur, req.items)
            cur.execute(
                "DELETE FROM model_look_items WHERE model_look_id = %s",
                (look_id,),
            )
            visible_product_ids: list[int] = []
            for item in req.items:
                cur.execute(
                    """
                    INSERT INTO model_look_items (
                        model_look_id, product_id, variant_id,
                        layer_group, layer_order, worn_size_note, layer_note,
                        is_visible_on_photo
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        look_id,
                        item.product_id,
                        item.variant_id,
                        item.layer_group,
                        item.layer_order,
                        item.worn_size_note,
                        item.layer_note,
                        item.is_visible_on_photo,
                    ),
                )
                if item.is_visible_on_photo:
                    visible_product_ids.append(item.product_id)

            # Прибираємо застарілі on-model фото для прихованих або видалених товарів
            if visible_product_ids:
                cur.execute(
                    """
                    DELETE FROM product_images
                    WHERE image_role = 'product_on_model'
                      AND source_model_look_id = %s
                      AND NOT (product_id = ANY(%s))
                    """,
                    (look_id, visible_product_ids),
                )
            else:
                cur.execute(
                    """
                    DELETE FROM product_images
                    WHERE image_role = 'product_on_model'
                      AND source_model_look_id = %s
                    """,
                    (look_id,),
                )

        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="model_look.update",
            entity_type="model_look",
            entity_id=look_id,
            before_state={"status": existing["status"]},
            after_state={"status": new_status, "full_look_asset_id": new_asset_id},
        )
    updated = get_model_look_by_id(look_id)
    if updated is None:
        raise NotFoundError("Фулл-лук моделі не знайдено")
    return updated


def delete_model_look(look_id: int, actor: dict[str, Any]) -> dict[str, Any]:
    """Видалити фулл-лук моделі під RBAC (опублікований видаляє лише адміністратор)."""
    is_admin = actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT id, code, status FROM model_looks WHERE id = %s FOR UPDATE",
            (look_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Фулл-лук моделі не знайдено")
        if not is_admin and existing["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Видаляти опублікований або архівний фулл-лук може лише адміністратор"
            )
        cur.execute("DELETE FROM model_looks WHERE id = %s", (look_id,))
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="model_look.delete",
            entity_type="model_look",
            entity_id=look_id,
            before_state={"code": existing["code"], "status": existing["status"]},
            after_state=None,
        )
        return {"deleted_look_id": look_id, "code": existing["code"]}


def list_public_models() -> list[dict[str, Any]]:
    """Повернути публічний каталог активних моделей бренду (без приватних полів)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bm.*,
                   av.url AS avatar_url,
                   COUNT(DISTINCT ml.id) FILTER (
                       WHERE ml.status = 'published'
                         AND ml.full_look_asset_id IS NOT NULL
                         AND lma.is_public = TRUE
                         AND lma.status = 'published'
                         AND NOT starts_with(lma.url, 'private://')
                   ) AS published_looks_count
            FROM brand_models bm
            LEFT JOIN media_assets av
                ON av.id = bm.avatar_asset_id
                AND av.is_public = TRUE
                AND av.status = 'published'
                AND NOT starts_with(av.url, 'private://')
            LEFT JOIN model_looks ml ON ml.model_id = bm.id
            LEFT JOIN media_assets lma ON lma.id = ml.full_look_asset_id
            WHERE bm.is_public = TRUE AND bm.is_active = TRUE
            GROUP BY bm.id, av.url
            ORDER BY bm.id ASC
            """
        )
        result: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item = _format_model(row, include_internal=False)
            item["published_looks_count"] = int(row["published_looks_count"])
            result.append(item)
        return result


def get_public_model_by_slug(slug: str) -> dict[str, Any] | None:
    """Повернути публічну картку моделі за slug із опублікованими луками й фото."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bm.*, av.url AS avatar_url
            FROM brand_models bm
            LEFT JOIN media_assets av
                ON av.id = bm.avatar_asset_id
                AND av.is_public = TRUE
                AND av.status = 'published'
                AND NOT starts_with(av.url, 'private://')
            WHERE bm.slug = %s
              AND bm.is_public = TRUE
              AND bm.is_active = TRUE
            """,
            (slug.strip().lower(),),
        )
        row = cur.fetchone()
        if row is None:
            return None
        mid = int(row["id"])
        refs_map = _load_model_references_map(cur, [mid], only_public=True)
        looks = _list_looks_in_cursor(
            cur,
            model_id=mid,
            only_published=True,
            include_internal=False,
        )
        item = _format_model(row, include_internal=False)
        item["public_references"] = refs_map.get(mid, [])
        item["looks"] = looks
        return item


def list_public_looks(
    *,
    model_slug: str | None = None,
    collection_slug: str | None = None,
) -> list[dict[str, Any]]:
    """Повернути опубліковані фулл-луки моделей для вітрини з фільтрами без N+1."""
    with get_connection() as conn, conn.cursor() as cur:
        model_id: int | None = None
        if model_slug and model_slug.strip():
            cur.execute(
                """
                SELECT id FROM brand_models
                WHERE slug = %s AND is_public = TRUE AND is_active = TRUE
                """,
                (model_slug.strip().lower(),),
            )
            mrow = cur.fetchone()
            if mrow is None:
                return []
            model_id = int(mrow["id"])

        collection_id: int | None = None
        if collection_slug and collection_slug.strip():
            cur.execute(
                """
                SELECT id FROM collections
                WHERE slug = %s AND status = 'published'
                """,
                (collection_slug.strip().lower(),),
            )
            crow = cur.fetchone()
            if crow is None:
                return []
            collection_id = int(crow["id"])

        return _list_looks_in_cursor(
            cur,
            model_id=model_id,
            collection_id=collection_id,
            only_published=True,
            include_internal=False,
        )


def get_public_look_by_code(code: str) -> dict[str, Any] | None:
    """Повернути один опублікований фулл-лук моделі за унікальним кодом."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT ml.*,
                   bm.code AS model_code,
                   bm.slug AS model_slug,
                   bm.display_name AS model_display_name,
                   bm.height_cm AS model_height_cm,
                   bm.default_top_size AS model_default_top_size,
                   bm.default_bottom_size AS model_default_bottom_size,
                   c.code AS collection_code,
                   c.slug AS collection_slug,
                   c.title AS collection_title,
                   ma.url AS full_look_image_url
            FROM model_looks ml
            JOIN brand_models bm ON bm.id = ml.model_id
            LEFT JOIN collections c
                ON c.id = ml.collection_id AND c.status = 'published'
            JOIN media_assets ma ON ma.id = ml.full_look_asset_id
            WHERE ml.code = %s
              AND ml.status = 'published'
              AND bm.is_public = TRUE
              AND bm.is_active = TRUE
              AND ma.is_public = TRUE
              AND ma.status = 'published'
              AND NOT starts_with(ma.url, 'private://')
            """,
            (code.strip(),),
        )
        row = cur.fetchone()
        if row is None:
            return None
        lid = int(row["id"])
        items_map = _load_look_items_map(cur, [lid], only_published_products=True)
        scenes_map = _load_linked_scenes_map(cur, [lid], only_published=True)
        return _format_look(
            row,
            items=items_map.get(lid, []),
            editorial_scenes=scenes_map.get(lid, []),
            include_internal=False,
        )


def list_public_looks_for_product(cur: Any, product_id: int) -> list[dict[str, Any]]:
    """Повернути опубліковані фулл-луки моделей, де одягнений цей товар (для PDP)."""
    cur.execute(
        """
        SELECT ml.id, ml.code, ml.title, ml.subtitle,
               ma.url AS full_look_image_url,
               bm.id AS model_id, bm.code AS model_code, bm.slug AS model_slug,
               bm.display_name AS model_display_name, bm.height_cm AS model_height_cm,
               mli.layer_group, mli.worn_size_note, mli.layer_note,
               pv.size AS variant_size, pv.color AS variant_color
        FROM model_look_items mli
        JOIN model_looks ml ON ml.id = mli.model_look_id
        JOIN brand_models bm ON bm.id = ml.model_id
        JOIN media_assets ma ON ma.id = ml.full_look_asset_id
        LEFT JOIN product_variants pv ON pv.id = mli.variant_id
        WHERE mli.product_id = %s
          AND mli.is_visible_on_photo = TRUE
          AND ml.status = 'published'
          AND bm.is_public = TRUE
          AND bm.is_active = TRUE
          AND ma.is_public = TRUE
          AND ma.status = 'published'
          AND NOT starts_with(ma.url, 'private://')
        ORDER BY ml.sort_order, ml.id
        """,
        (product_id,),
    )
    return [
        {
            "look_id": int(row["id"]),
            "look_code": row["code"],
            "look_title": row["title"],
            "look_subtitle": row["subtitle"],
            "full_look_image_url": row["full_look_image_url"],
            "layer_group": row["layer_group"],
            "worn_size_note": row["worn_size_note"],
            "layer_note": row["layer_note"],
            "variant_size": row["variant_size"],
            "variant_color": row["variant_color"],
            "model": {
                "id": int(row["model_id"]),
                "code": row["model_code"],
                "slug": row["model_slug"],
                "display_name": row["model_display_name"],
                "height_cm": row["model_height_cm"],
            },
        }
        for row in cur.fetchall()
    ]
