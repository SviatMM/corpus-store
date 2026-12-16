"""Репозиторій DAM-медіа, родоводу асетів, AI-шаблонів, брифів і readiness дропу."""

import json
from typing import Any

import psycopg

from core.exceptions import ConflictError, ForbiddenError, NotFoundError, StoreError
from db.connection import escape_ilike, get_connection
from repositories.audit_repo import record_audit_log
from schemas.creative import (
    MediaAssetCreate,
    MediaAssetSourceLinkCreate,
    MediaAssetUpdate,
    MediaBriefCompleteRequest,
    MediaBriefCreate,
    MediaBriefUpdate,
    MediaTemplateCreate,
    MediaTemplateUpdate,
)


def _format_asset(row: dict[str, Any]) -> dict[str, Any]:
    """Відформатувати рядок media_assets у чистий JSON-сумісний словник."""
    return {
        "id": int(row["id"]),
        "code": row["code"],
        "asset_kind": row["asset_kind"],
        "media_type": row["media_type"],
        "url": row["url"],
        "mime_type": row["mime_type"],
        "width_px": row["width_px"],
        "height_px": row["height_px"],
        "duration_sec": (
            float(row["duration_sec"]) if row["duration_sec"] is not None else None
        ),
        "size_bytes": int(row["size_bytes"]) if row["size_bytes"] is not None else None,
        "aspect_ratio": row["aspect_ratio"],
        "alt_text": row["alt_text"],
        "source_type": row["source_type"],
        "generator_tool": row["generator_tool"],
        "template_id": row["template_id"],
        "prompt_used": row["prompt_used"],
        "status": row["status"],
        "is_public": bool(row["is_public"]),
        "created_by_user_id": row["created_by_user_id"],
        "approved_by_user_id": row["approved_by_user_id"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


def _format_template(row: dict[str, Any]) -> dict[str, Any]:
    """Відформатувати рядок media_templates у чистий словник для API й render-packet."""
    return {
        "id": int(row["id"]),
        "code": row["code"],
        "title": row["title"],
        "target_asset_kind": row["target_asset_kind"],
        "generator_tool": row["generator_tool"],
        "aspect_ratio": row["aspect_ratio"],
        "target_resolution": row["target_resolution"],
        "output_format": row["output_format"],
        "output_dir": row["output_dir"],
        "filename_pattern": row["filename_pattern"],
        "required_ingredients": list(row["required_ingredients_json"] or []),
        "prompt_template": row["prompt_template"],
        "negative_prompt": row["negative_prompt"],
        "quality_checklist": list(row["quality_checklist_json"] or []),
        "version": int(row["version"]),
        "is_active": bool(row["is_active"]),
        "created_by_user_id": row["created_by_user_id"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


def _format_brief(row: dict[str, Any]) -> dict[str, Any]:
    """Відформатувати рядок media_production_briefs у JSON-сумісний словник."""
    return {
        "id": int(row["id"]),
        "code": row["code"],
        "title": row["title"],
        "template_id": int(row["template_id"]),
        "template_code": row.get("template_code"),
        "target_asset_kind": row["target_asset_kind"],
        "collection_id": row["collection_id"],
        "product_id": row["product_id"],
        "model_id": row["model_id"],
        "model_look_id": row["model_look_id"],
        "lookbook_id": row["lookbook_id"],
        "source_asset_id": row["source_asset_id"],
        "prompt_overrides": dict(row["prompt_overrides_json"] or {}),
        "status": row["status"],
        "result_asset_id": row["result_asset_id"],
        "result_asset_url": row.get("result_asset_url"),
        "created_by_user_id": row["created_by_user_id"],
        "assigned_to_user_id": row["assigned_to_user_id"],
        "notes": row["notes"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "completed_at": (
            row["completed_at"].isoformat() if row["completed_at"] is not None else None
        ),
    }


def _load_asset_lineage(
    cur: Any,
    asset_ids: list[int],
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, list[dict[str, Any]]]]:
    """Пакетно завантажити вхідні референси (sources) і похідні (derivatives)."""
    sources_map: dict[int, list[dict[str, Any]]] = {aid: [] for aid in asset_ids}
    deriv_map: dict[int, list[dict[str, Any]]] = {aid: [] for aid in asset_ids}
    if not asset_ids:
        return sources_map, deriv_map

    # 1. Завантажуємо батьківські інгредієнти, з яких згенеровано кожен асет
    cur.execute(
        """
        SELECT mas.id, mas.target_asset_id, mas.source_asset_id,
               mas.relation_role, mas.notes, mas.created_at,
               sa.code AS source_code, sa.asset_kind AS source_kind,
               sa.url AS source_url, sa.media_type AS source_media_type
        FROM media_asset_sources mas
        JOIN media_assets sa ON sa.id = mas.source_asset_id
        WHERE mas.target_asset_id = ANY(%s)
        ORDER BY mas.id
        """,
        (asset_ids,),
    )
    for row in cur.fetchall():
        sources_map[int(row["target_asset_id"])].append(
            {
                "link_id": int(row["id"]),
                "source_asset_id": int(row["source_asset_id"]),
                "source_code": row["source_code"],
                "source_kind": row["source_kind"],
                "source_url": row["source_url"],
                "source_media_type": row["source_media_type"],
                "relation_role": row["relation_role"],
                "notes": row["notes"],
                "created_at": row["created_at"].isoformat(),
            }
        )

    # 2. Завантажуємо похідні асети, що посилаються на ці асети як на джерело
    cur.execute(
        """
        SELECT mas.id, mas.target_asset_id, mas.source_asset_id,
               mas.relation_role, mas.notes, mas.created_at,
               ta.code AS target_code, ta.asset_kind AS target_kind,
               ta.url AS target_url, ta.media_type AS target_media_type
        FROM media_asset_sources mas
        JOIN media_assets ta ON ta.id = mas.target_asset_id
        WHERE mas.source_asset_id = ANY(%s)
        ORDER BY mas.id
        """,
        (asset_ids,),
    )
    for row in cur.fetchall():
        deriv_map[int(row["source_asset_id"])].append(
            {
                "link_id": int(row["id"]),
                "target_asset_id": int(row["target_asset_id"]),
                "target_code": row["target_code"],
                "target_kind": row["target_kind"],
                "target_url": row["target_url"],
                "target_media_type": row["target_media_type"],
                "relation_role": row["relation_role"],
                "notes": row["notes"],
                "created_at": row["created_at"].isoformat(),
            }
        )

    return sources_map, deriv_map


def list_media_assets(
    *,
    asset_kind: str | None = None,
    status: str | None = None,
    media_type: str | None = None,
    source_type: str | None = None,
    query: str = "",
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Завантажити список медіа-асетів DAM із фільтрами та родоводом без N+1."""
    safe_limit = max(1, min(int(limit), 300))
    clean_q = f"%{escape_ilike(query.strip())}%" if query.strip() else None
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Фільтруємо media_assets параметризованим запитом без динамічного SQL
        cur.execute(
            """
            SELECT *
            FROM media_assets
            WHERE (%s::text IS NULL OR asset_kind = %s)
              AND (%s::text IS NULL OR status = %s)
              AND (%s::text IS NULL OR media_type = %s)
              AND (%s::text IS NULL OR source_type = %s)
              AND (
                  %s::text IS NULL
                  OR code ILIKE %s ESCAPE '\\'
                  OR url ILIKE %s ESCAPE '\\'
                  OR alt_text ILIKE %s ESCAPE '\\'
              )
            ORDER BY created_at DESC, id DESC
            LIMIT %s
            """,
            (
                asset_kind,
                asset_kind,
                status,
                status,
                media_type,
                media_type,
                source_type,
                source_type,
                clean_q,
                clean_q,
                clean_q,
                clean_q,
                safe_limit,
            ),
        )
        rows = cur.fetchall()
        asset_ids = [int(r["id"]) for r in rows]
        sources_map, deriv_map = _load_asset_lineage(cur, asset_ids)

        # 2. Повертаємо відформатовані асети зі зв'язками родоводу
        result: list[dict[str, Any]] = []
        for row in rows:
            item = _format_asset(row)
            aid = item["id"]
            item["sources"] = sources_map.get(aid, [])
            item["derivatives"] = deriv_map.get(aid, [])
            result.append(item)
        return result


def get_media_asset_by_id(asset_id: int) -> dict[str, Any] | None:
    """Завантажити один медіа-асет за ID разом із його sources і derivatives."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM media_assets WHERE id = %s", (asset_id,))
        row = cur.fetchone()
        if row is None:
            return None
        aid = int(row["id"])
        sources_map, deriv_map = _load_asset_lineage(cur, [aid])
        item = _format_asset(row)
        item["sources"] = sources_map.get(aid, [])
        item["derivatives"] = deriv_map.get(aid, [])
        return item


def get_asset_owner_user_ids(asset_id: int) -> set[int]:
    """Знайти user_id моделей, до чиїх референсів чи аватара прив'язаний асет."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT bm.user_id
            FROM brand_models bm
            LEFT JOIN model_reference_assets mra ON mra.model_id = bm.id
            LEFT JOIN model_looks ml ON ml.model_id = bm.id
            WHERE bm.user_id IS NOT NULL
              AND bm.is_active = TRUE
              AND (
                  mra.media_asset_id = %s
                  OR bm.avatar_asset_id = %s
                  OR ml.full_look_asset_id = %s
              )
            """,
            (asset_id, asset_id, asset_id),
        )
        return {int(row["user_id"]) for row in cur.fetchall()}


def create_media_asset(actor: dict[str, Any], req: MediaAssetCreate) -> dict[str, Any]:
    """Зареєструвати новий медіа-асет у DAM із RBAC-перевіркою статусу та аудитом."""
    is_admin = actor.get("role") == "admin"
    if not is_admin and req.status == "published":
        raise ForbiddenError(
            "Переводити медіа-асет одразу у published може лише адміністратор"
        )
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. За наявності template_id перевіряємо існування шаблону
            if req.template_id is not None:
                cur.execute(
                    "SELECT id FROM media_templates WHERE id = %s",
                    (req.template_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Шаблон генерації не знайдено")

            # 2. Вставляємо запис у media_assets
            cur.execute(
                """
                INSERT INTO media_assets (
                    code, asset_kind, media_type, url, mime_type,
                    width_px, height_px, duration_sec, size_bytes,
                    aspect_ratio, alt_text, source_type, generator_tool,
                    template_id, prompt_used, status, is_public,
                    created_by_user_id, approved_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING *
                """,
                (
                    req.code,
                    req.asset_kind,
                    req.media_type,
                    req.url,
                    req.mime_type,
                    req.width_px,
                    req.height_px,
                    req.duration_sec,
                    req.size_bytes,
                    req.aspect_ratio,
                    req.alt_text,
                    req.source_type,
                    req.generator_tool,
                    req.template_id,
                    req.prompt_used,
                    req.status,
                    req.is_public,
                    actor["id"],
                    actor["id"] if req.status == "published" else None,
                ),
            )
            saved = cur.fetchone()
            item = _format_asset(saved)
            item["sources"] = []
            item["derivatives"] = []

            # 3. Записуємо аудит створення асету
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_asset.create",
                entity_type="media_asset",
                entity_id=item["id"],
                before_state=None,
                after_state={
                    "code": item["code"],
                    "asset_kind": item["asset_kind"],
                    "url": item["url"],
                    "status": item["status"],
                },
            )
            return item
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Медіа-асет із таким кодом або URL уже зареєстровано в DAM"
        ) from err


def update_media_asset(
    asset_id: int,
    actor: dict[str, Any],
    req: MediaAssetUpdate,
) -> dict[str, Any]:
    """Оновити метадані або статус асету DAM із захистом опублікованого контенту."""
    is_admin = actor.get("role") == "admin"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Блокуємо запис FOR UPDATE і перевіряємо RBAC-обмеження
        cur.execute(
            "SELECT * FROM media_assets WHERE id = %s FOR UPDATE",
            (asset_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Медіа-асет не знайдено")
        if not is_admin and existing["status"] in ("published", "archived"):
            raise ForbiddenError(
                "Редагувати опублікований або архівний асет може лише адміністратор"
            )
        if not is_admin and req.status == "published":
            raise ForbiddenError(
                "Переводити медіа-асет у published може лише адміністратор"
            )

        fields = req.model_fields_set
        new_template_id = (
            req.template_id if "template_id" in fields else existing["template_id"]
        )
        if new_template_id is not None:
            cur.execute(
                "SELECT id FROM media_templates WHERE id = %s",
                (new_template_id,),
            )
            if cur.fetchone() is None:
                raise NotFoundError("Шаблон генерації не знайдено")

        new_status = (
            req.status
            if "status" in fields and req.status is not None
            else existing["status"]
        )
        new_is_public = (
            req.is_public
            if "is_public" in fields and req.is_public is not None
            else existing["is_public"]
        )
        if existing["url"].startswith("private://") and new_is_public:
            raise StoreError(
                "Приватний асет private://creative/... не може мати is_public=True"
            )
        approved_by = existing["approved_by_user_id"]
        if new_status == "published" and approved_by is None:
            approved_by = actor["id"]

        # 2. Оновлюємо рядок у media_assets
        cur.execute(
            """
            UPDATE media_assets
            SET asset_kind = %s,
                alt_text = %s,
                aspect_ratio = %s,
                width_px = %s,
                height_px = %s,
                duration_sec = %s,
                generator_tool = %s,
                template_id = %s,
                prompt_used = %s,
                status = %s,
                is_public = %s,
                approved_by_user_id = %s,
                updated_at = now()
            WHERE id = %s
            RETURNING *
            """,
            (
                req.asset_kind
                if "asset_kind" in fields and req.asset_kind is not None
                else existing["asset_kind"],
                req.alt_text
                if "alt_text" in fields and req.alt_text is not None
                else existing["alt_text"],
                req.aspect_ratio
                if "aspect_ratio" in fields
                else existing["aspect_ratio"],
                req.width_px if "width_px" in fields else existing["width_px"],
                req.height_px if "height_px" in fields else existing["height_px"],
                req.duration_sec
                if "duration_sec" in fields
                else existing["duration_sec"],
                req.generator_tool
                if "generator_tool" in fields
                else existing["generator_tool"],
                new_template_id,
                req.prompt_used
                if "prompt_used" in fields and req.prompt_used is not None
                else existing["prompt_used"],
                new_status,
                new_is_public,
                approved_by,
                asset_id,
            ),
        )
        updated = cur.fetchone()
        sources_map, deriv_map = _load_asset_lineage(cur, [asset_id])
        item = _format_asset(updated)
        item["sources"] = sources_map.get(asset_id, [])
        item["derivatives"] = deriv_map.get(asset_id, [])

        # 3. Фіксуємо аудит зміни статусу/атрибутів
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="media_asset.update",
            entity_type="media_asset",
            entity_id=asset_id,
            before_state={
                "status": existing["status"],
                "is_public": bool(existing["is_public"]),
            },
            after_state={
                "status": item["status"],
                "is_public": item["is_public"],
            },
        )
        return item


def add_media_asset_source(
    target_asset_id: int,
    actor: dict[str, Any],
    req: MediaAssetSourceLinkCreate,
) -> dict[str, Any]:
    """Прив'язати інгредієнт-джерело до похідного асету (з захистом від циклів)."""
    if target_asset_id == req.source_asset_id:
        raise StoreError("Асет не може посилатися на самого себе як на джерело")

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо існування обох асетів і відсутність зворотного циклу
            cur.execute(
                "SELECT id FROM media_assets WHERE id = ANY(%s)",
                ([target_asset_id, req.source_asset_id],),
            )
            found = {int(r["id"]) for r in cur.fetchall()}
            if target_asset_id not in found or req.source_asset_id not in found:
                raise NotFoundError("Цільовий або вихідний медіа-асет не знайдено")

            cur.execute(
                """
                WITH RECURSIVE ancestry AS (
                    SELECT source_asset_id, target_asset_id
                    FROM media_asset_sources
                    WHERE target_asset_id = %s
                    UNION
                    SELECT mas.source_asset_id, mas.target_asset_id
                    FROM media_asset_sources mas
                    JOIN ancestry a ON mas.target_asset_id = a.source_asset_id
                )
                SELECT 1
                FROM ancestry
                WHERE source_asset_id = %s
                LIMIT 1
                """,
                (req.source_asset_id, target_asset_id),
            )
            if cur.fetchone() is not None:
                raise ConflictError(
                    "Виявлено циклічний зв'язок походження між цими асетами"
                )

            # 2. Додаємо запис у media_asset_sources та аудит
            cur.execute(
                """
                INSERT INTO media_asset_sources (
                    target_asset_id, source_asset_id, relation_role, notes
                )
                VALUES (%s, %s, %s, %s)
                RETURNING id, created_at
                """,
                (target_asset_id, req.source_asset_id, req.relation_role, req.notes),
            )
            row = cur.fetchone()
            link_id = int(row["id"])
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_asset_source.create",
                entity_type="media_asset",
                entity_id=target_asset_id,
                before_state=None,
                after_state={
                    "link_id": link_id,
                    "source_asset_id": req.source_asset_id,
                    "relation_role": req.relation_role,
                },
            )
            return {
                "link_id": link_id,
                "target_asset_id": target_asset_id,
                "source_asset_id": req.source_asset_id,
                "relation_role": req.relation_role,
                "notes": req.notes,
                "created_at": row["created_at"].isoformat(),
            }
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Такий зв'язок походження вже зафіксовано") from err


def delete_media_asset_source(
    target_asset_id: int,
    link_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Видалити зв'язок походження асету за ID та записати дію в аудит."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM media_asset_sources
            WHERE id = %s AND target_asset_id = %s
            RETURNING id, source_asset_id, relation_role
            """,
            (link_id, target_asset_id),
        )
        deleted = cur.fetchone()
        if deleted is None:
            raise NotFoundError("Зв'язок походження медіа-асету не знайдено")
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="media_asset_source.delete",
            entity_type="media_asset",
            entity_id=target_asset_id,
            before_state={
                "link_id": link_id,
                "source_asset_id": int(deleted["source_asset_id"]),
                "relation_role": deleted["relation_role"],
            },
            after_state=None,
        )
        return {"deleted_link_id": link_id, "target_asset_id": target_asset_id}


def list_media_templates(
    *,
    target_asset_kind: str | None = None,
    only_active: bool = False,
) -> list[dict[str, Any]]:
    """Завантажити шаблони AI-генерації та студійної зйомки з media_templates."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT *
            FROM media_templates
            WHERE (%s::text IS NULL OR target_asset_kind = %s)
              AND (%s = FALSE OR is_active = TRUE)
            ORDER BY target_asset_kind, id
            """,
            (target_asset_kind, target_asset_kind, only_active),
        )
        return [_format_template(row) for row in cur.fetchall()]


def create_media_template(
    actor: dict[str, Any],
    req: MediaTemplateCreate,
) -> dict[str, Any]:
    """Створити новий версіонований шаблон генерації фото або відео."""
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO media_templates (
                    code, title, target_asset_kind, generator_tool, aspect_ratio,
                    target_resolution, output_format, output_dir, filename_pattern,
                    required_ingredients_json, prompt_template, negative_prompt,
                    quality_checklist_json, version, is_active, created_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s::jsonb, %s, %s, %s::jsonb, 1, %s, %s
                )
                RETURNING *
                """,
                (
                    req.code,
                    req.title,
                    req.target_asset_kind,
                    req.generator_tool,
                    req.aspect_ratio,
                    req.target_resolution,
                    req.output_format,
                    req.output_dir,
                    req.filename_pattern,
                    json.dumps(req.required_ingredients, ensure_ascii=False),
                    req.prompt_template,
                    req.negative_prompt,
                    json.dumps(req.quality_checklist, ensure_ascii=False),
                    req.is_active,
                    actor["id"],
                ),
            )
            saved = _format_template(cur.fetchone())
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_template.create",
                entity_type="media_template",
                entity_id=saved["id"],
                before_state=None,
                after_state={"code": saved["code"], "version": saved["version"]},
            )
            return saved
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Шаблон генерації з таким кодом уже існує") from err


def update_media_template(
    template_id: int,
    actor: dict[str, Any],
    req: MediaTemplateUpdate,
) -> dict[str, Any]:
    """Оновити шаблон генерації з автоматичним інкрементом версії."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM media_templates WHERE id = %s FOR UPDATE",
            (template_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Шаблон генерації не знайдено")

        fields = req.model_fields_set
        req_ing = (
            req.required_ingredients
            if "required_ingredients" in fields and req.required_ingredients is not None
            else list(existing["required_ingredients_json"] or [])
        )
        checklist = (
            req.quality_checklist
            if "quality_checklist" in fields and req.quality_checklist is not None
            else list(existing["quality_checklist_json"] or [])
        )

        cur.execute(
            """
            UPDATE media_templates
            SET title = %s,
                generator_tool = %s,
                aspect_ratio = %s,
                target_resolution = %s,
                output_format = %s,
                output_dir = %s,
                filename_pattern = %s,
                required_ingredients_json = %s::jsonb,
                prompt_template = %s,
                negative_prompt = %s,
                quality_checklist_json = %s::jsonb,
                is_active = %s,
                version = version + 1,
                updated_at = now()
            WHERE id = %s
            RETURNING *
            """,
            (
                req.title
                if "title" in fields and req.title is not None
                else existing["title"],
                req.generator_tool
                if "generator_tool" in fields and req.generator_tool is not None
                else existing["generator_tool"],
                req.aspect_ratio
                if "aspect_ratio" in fields and req.aspect_ratio is not None
                else existing["aspect_ratio"],
                req.target_resolution
                if "target_resolution" in fields and req.target_resolution is not None
                else existing["target_resolution"],
                req.output_format
                if "output_format" in fields and req.output_format is not None
                else existing["output_format"],
                req.output_dir
                if "output_dir" in fields and req.output_dir is not None
                else existing["output_dir"],
                req.filename_pattern
                if "filename_pattern" in fields and req.filename_pattern is not None
                else existing["filename_pattern"],
                json.dumps(req_ing, ensure_ascii=False),
                req.prompt_template
                if "prompt_template" in fields and req.prompt_template is not None
                else existing["prompt_template"],
                req.negative_prompt
                if "negative_prompt" in fields and req.negative_prompt is not None
                else existing["negative_prompt"],
                json.dumps(checklist, ensure_ascii=False),
                req.is_active
                if "is_active" in fields and req.is_active is not None
                else existing["is_active"],
                template_id,
            ),
        )
        updated = _format_template(cur.fetchone())
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="media_template.update",
            entity_type="media_template",
            entity_id=template_id,
            before_state={"version": int(existing["version"])},
            after_state={"version": updated["version"]},
        )
        return updated


def list_media_briefs(
    *,
    collection_id: int | None = None,
    status: str | None = None,
    target_asset_kind: str | None = None,
) -> list[dict[str, Any]]:
    """Завантажити виробничі бріфи (ТЗ на генерацію/зйомку) із фільтрами."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT b.*,
                   t.code AS template_code,
                   ra.url AS result_asset_url
            FROM media_production_briefs b
            JOIN media_templates t ON t.id = b.template_id
            LEFT JOIN media_assets ra ON ra.id = b.result_asset_id
            WHERE (%s::bigint IS NULL OR b.collection_id = %s)
              AND (%s::text IS NULL OR b.status = %s)
              AND (%s::text IS NULL OR b.target_asset_kind = %s)
            ORDER BY b.created_at DESC, b.id DESC
            """,
            (
                collection_id,
                collection_id,
                status,
                status,
                target_asset_kind,
                target_asset_kind,
            ),
        )
        return [_format_brief(row) for row in cur.fetchall()]


def create_media_brief(
    actor: dict[str, Any],
    req: MediaBriefCreate,
) -> dict[str, Any]:
    """Створити структурований бриф (ТЗ) для AI-генератора або студійної зйомки."""
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Перевіряємо існування шаблону та пов'язаних об'єктів
            cur.execute(
                "SELECT id, code, target_asset_kind FROM media_templates WHERE id = %s",
                (req.template_id,),
            )
            tpl = cur.fetchone()
            if tpl is None:
                raise NotFoundError("Шаблон генерації не знайдено")

            resolved_kind = req.target_asset_kind or tpl["target_asset_kind"]

            if req.collection_id is not None:
                cur.execute(
                    "SELECT id FROM collections WHERE id = %s",
                    (req.collection_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Колекцію не знайдено")
            if req.product_id is not None:
                cur.execute("SELECT id FROM products WHERE id = %s", (req.product_id,))
                if cur.fetchone() is None:
                    raise NotFoundError("Товар не знайдено")
            if req.model_id is not None:
                cur.execute(
                    "SELECT id FROM brand_models WHERE id = %s",
                    (req.model_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Картку моделі не знайдено")
            model_id: int | None = req.model_id
            collection_id: int | None = req.collection_id
            if req.model_look_id is not None:
                cur.execute(
                    "SELECT id, model_id, collection_id FROM model_looks WHERE id = %s",
                    (req.model_look_id,),
                )
                ml = cur.fetchone()
                if ml is None:
                    raise NotFoundError("Фулл-лук моделі не знайдено")
                model_id = req.model_id or int(ml["model_id"])
                collection_id = req.collection_id or ml["collection_id"]

            if req.lookbook_id is not None:
                cur.execute(
                    "SELECT id FROM lookbooks WHERE id = %s",
                    (req.lookbook_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Сцену Lookbook не знайдено")
            if req.source_asset_id is not None:
                cur.execute(
                    "SELECT id FROM media_assets WHERE id = %s",
                    (req.source_asset_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Базовий медіа-асет не знайдено")
            if req.assigned_to_user_id is not None:
                cur.execute(
                    "SELECT id FROM users WHERE id = %s",
                    (req.assigned_to_user_id,),
                )
                if cur.fetchone() is None:
                    raise NotFoundError("Користувача-виконавця брифу не знайдено")

            # 2. Зберігаємо бриф у media_production_briefs і пишемо аудит
            cur.execute(
                """
                INSERT INTO media_production_briefs (
                    code, title, template_id, target_asset_kind,
                    collection_id, product_id, model_id, model_look_id,
                    lookbook_id, source_asset_id, prompt_overrides_json,
                    status, created_by_user_id, assigned_to_user_id, notes
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s::jsonb, 'queued', %s, %s, %s
                )
                RETURNING *
                """,
                (
                    req.code,
                    req.title,
                    req.template_id,
                    resolved_kind,
                    collection_id,
                    req.product_id,
                    model_id,
                    req.model_look_id,
                    req.lookbook_id,
                    req.source_asset_id,
                    json.dumps(req.prompt_overrides, ensure_ascii=False),
                    actor["id"],
                    req.assigned_to_user_id,
                    req.notes,
                ),
            )
            saved = cur.fetchone()
            saved["template_code"] = tpl["code"]
            saved["result_asset_url"] = None
            brief = _format_brief(saved)

            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_brief.create",
                entity_type="media_brief",
                entity_id=brief["id"],
                before_state=None,
                after_state={
                    "code": brief["code"],
                    "target_asset_kind": brief["target_asset_kind"],
                    "status": brief["status"],
                },
            )
            return brief
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError("Бриф із таким кодом уже існує") from err


def update_media_brief(
    brief_id: int,
    actor: dict[str, Any],
    req: MediaBriefUpdate,
) -> dict[str, Any]:
    """Оновити статус, нотатки або параметри промпта виробничого брифу."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM media_production_briefs WHERE id = %s FOR UPDATE",
            (brief_id,),
        )
        existing = cur.fetchone()
        if existing is None:
            raise NotFoundError("Бриф генерації не знайдено")

        fields = req.model_fields_set
        new_assigned = (
            req.assigned_to_user_id
            if "assigned_to_user_id" in fields
            else existing["assigned_to_user_id"]
        )
        if new_assigned is not None:
            cur.execute("SELECT id FROM users WHERE id = %s", (new_assigned,))
            if cur.fetchone() is None:
                raise NotFoundError("Користувача-виконавця брифу не знайдено")
        new_overrides = (
            req.prompt_overrides
            if "prompt_overrides" in fields and req.prompt_overrides is not None
            else dict(existing["prompt_overrides_json"] or {})
        )
        new_status = (
            req.status
            if "status" in fields and req.status is not None
            else existing["status"]
        )
        cur.execute(
            """
            UPDATE media_production_briefs
            SET title = %s,
                status = %s,
                prompt_overrides_json = %s::jsonb,
                assigned_to_user_id = %s,
                notes = %s,
                updated_at = now()
            WHERE id = %s
            RETURNING *
            """,
            (
                req.title
                if "title" in fields and req.title is not None
                else existing["title"],
                new_status,
                json.dumps(new_overrides, ensure_ascii=False),
                req.assigned_to_user_id
                if "assigned_to_user_id" in fields
                else existing["assigned_to_user_id"],
                req.notes
                if "notes" in fields and req.notes is not None
                else existing["notes"],
                brief_id,
            ),
        )
        updated = cur.fetchone()
        cur.execute(
            "SELECT code FROM media_templates WHERE id = %s",
            (updated["template_id"],),
        )
        tpl = cur.fetchone()
        updated["template_code"] = tpl["code"] if tpl else None
        updated["result_asset_url"] = None
        if updated["result_asset_id"] is not None:
            cur.execute(
                "SELECT url FROM media_assets WHERE id = %s",
                (updated["result_asset_id"],),
            )
            ra = cur.fetchone()
            updated["result_asset_url"] = ra["url"] if ra else None

        brief = _format_brief(updated)
        record_audit_log(
            cur,
            actor_user_id=actor["id"],
            actor_role=actor.get("role"),
            action="media_brief.update",
            entity_type="media_brief",
            entity_id=brief_id,
            before_state={"status": existing["status"]},
            after_state={"status": brief["status"]},
        )
        return brief


def get_brief_render_context(brief_id: int) -> dict[str, Any] | None:
    """Зібрати повний контекст брифу (шаблон, модель, референси, лук, товари, бренд)."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо бриф і його шаблон
        cur.execute(
            """
            SELECT b.*, t.code AS template_code
            FROM media_production_briefs b
            JOIN media_templates t ON t.id = b.template_id
            WHERE b.id = %s
            """,
            (brief_id,),
        )
        brief_row = cur.fetchone()
        if brief_row is None:
            return None

        cur.execute(
            "SELECT * FROM media_templates WHERE id = %s",
            (brief_row["template_id"],),
        )
        template = _format_template(cur.fetchone())

        # 2. Завантажуємо пов'язану колекцію, товар, модель, фулл-лук і сцену
        collection: dict[str, Any] | None = None
        if brief_row["collection_id"] is not None:
            cur.execute(
                "SELECT id, code, slug, title, season FROM collections WHERE id = %s",
                (brief_row["collection_id"],),
            )
            collection = cur.fetchone()

        product: dict[str, Any] | None = None
        product_assets: list[dict[str, Any]] = []
        if brief_row["product_id"] is not None:
            cur.execute(
                """
                SELECT p.id, p.slug, p.name, p.description, p.safety_cert,
                       COALESCE(
                           (
                               SELECT pv.color FROM product_variants pv
                               WHERE pv.product_id = p.id
                               ORDER BY pv.id LIMIT 1
                           ),
                           ''
                       ) AS primary_color
                FROM products p
                WHERE p.id = %s
                """,
                (brief_row["product_id"],),
            )
            product = cur.fetchone()
            cur.execute(
                """
                SELECT ma.id, ma.code, ma.asset_kind, ma.url, ma.mime_type
                FROM product_images pi
                JOIN media_assets ma ON ma.id = pi.media_asset_id
                WHERE pi.product_id = %s
                ORDER BY pi.is_primary DESC, pi.sort_order, pi.id
                """,
                (brief_row["product_id"],),
            )
            product_assets = cur.fetchall()

        model_data: dict[str, Any] | None = None
        model_references: list[dict[str, Any]] = []
        if brief_row["model_id"] is not None:
            cur.execute(
                """
                SELECT id, code, slug, display_name, height_cm,
                       default_top_size, default_bottom_size, default_shoe_size,
                       appearance_prompt, flow_character_ref
                FROM brand_models
                WHERE id = %s
                """,
                (brief_row["model_id"],),
            )
            model_data = cur.fetchone()
            cur.execute(
                """
                SELECT mra.id AS ref_id, mra.reference_role, mra.is_primary,
                       ma.id AS asset_id, ma.code, ma.asset_kind, ma.url, ma.mime_type
                FROM model_reference_assets mra
                JOIN media_assets ma ON ma.id = mra.media_asset_id
                WHERE mra.model_id = %s
                ORDER BY mra.is_primary DESC, mra.sort_order, mra.id
                """,
                (brief_row["model_id"],),
            )
            model_references = cur.fetchall()

        model_look: dict[str, Any] | None = None
        look_items: list[dict[str, Any]] = []
        look_product_assets: list[dict[str, Any]] = []
        look_full_asset: dict[str, Any] | None = None
        if brief_row["model_look_id"] is not None:
            cur.execute(
                """
                SELECT id, code, title, subtitle, styling_notes, full_look_asset_id
                FROM model_looks
                WHERE id = %s
                """,
                (brief_row["model_look_id"],),
            )
            model_look = cur.fetchone()
            if model_look and model_look["full_look_asset_id"] is not None:
                cur.execute(
                    """
                    SELECT id, code, asset_kind, url, mime_type
                    FROM media_assets
                    WHERE id = %s
                    """,
                    (model_look["full_look_asset_id"],),
                )
                look_full_asset = cur.fetchone()
            cur.execute(
                """
                SELECT mli.product_id, mli.layer_group, mli.layer_order,
                       mli.worn_size_note, mli.layer_note, mli.is_visible_on_photo,
                       p.slug AS product_slug, p.name AS product_name,
                       pv.size AS variant_size, pv.color AS variant_color
                FROM model_look_items mli
                JOIN products p ON p.id = mli.product_id
                LEFT JOIN product_variants pv ON pv.id = mli.variant_id
                WHERE mli.model_look_id = %s
                  AND mli.is_visible_on_photo = TRUE
                ORDER BY mli.layer_order, mli.id
                """,
                (brief_row["model_look_id"],),
            )
            look_items = cur.fetchall()
            look_pids = [int(i["product_id"]) for i in look_items]
            if look_pids:
                cur.execute(
                    """
                    SELECT DISTINCT ON (pi.product_id)
                           pi.product_id, ma.id, ma.code, ma.asset_kind,
                           ma.url, ma.mime_type
                    FROM product_images pi
                    JOIN media_assets ma ON ma.id = pi.media_asset_id
                    WHERE pi.product_id = ANY(%s)
                      AND pi.image_role = 'product_studio'
                    ORDER BY pi.product_id, pi.is_primary DESC, pi.sort_order, pi.id
                    """,
                    (look_pids,),
                )
                look_product_assets = cur.fetchall()

        source_asset: dict[str, Any] | None = None
        if brief_row["source_asset_id"] is not None:
            cur.execute(
                """
                SELECT id, code, asset_kind, url, mime_type
                FROM media_assets
                WHERE id = %s
                """,
                (brief_row["source_asset_id"],),
            )
            source_asset = cur.fetchone()

        # 3. Завантажуємо еталонні брендові референси (SUTURA логотип)
        cur.execute(
            """
            SELECT id, code, asset_kind, url, mime_type
            FROM media_assets
            WHERE asset_kind = 'brand_reference' AND status <> 'archived'
            ORDER BY (mime_type = 'image/webp') DESC, id ASC
            LIMIT 4
            """
        )
        brand_references = cur.fetchall()

        return {
            "brief": _format_brief(brief_row),
            "template": template,
            "collection": collection,
            "product": product,
            "product_assets": product_assets,
            "model": model_data,
            "model_references": model_references,
            "model_look": model_look,
            "look_items": look_items,
            "look_product_assets": look_product_assets,
            "look_full_asset": look_full_asset,
            "source_asset": source_asset,
            "brand_references": brand_references,
        }


def complete_media_brief(
    brief_id: int,
    actor: dict[str, Any],
    req: MediaBriefCompleteRequest,
) -> dict[str, Any]:
    """Атомарно закрити бриф: створити асет, родовід і прив'язати до сутності."""
    is_admin = actor.get("role") == "admin"
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Блокуємо бриф FOR UPDATE, перевіряємо статус і забороняємо повтор
            cur.execute(
                """
                SELECT b.*, t.code AS template_code, t.generator_tool
                FROM media_production_briefs b
                JOIN media_templates t ON t.id = b.template_id
                WHERE b.id = %s
                FOR UPDATE OF b
                """,
                (brief_id,),
            )
            brief_row = cur.fetchone()
            if brief_row is None:
                raise NotFoundError("Бриф генерації не знайдено")
            if brief_row["status"] == "cancelled":
                raise StoreError("Неможливо завершити скасований бриф")
            if brief_row["status"] == "completed":
                raise ConflictError("Цей бриф уже завершено")

            asset_status = "ready" if req.mark_asset_ready else "draft"
            effective_public = (
                False if req.url.startswith("private://") else req.is_public
            )

            # 2. Реєструємо результуючий медіа-асет у DAM
            cur.execute(
                """
                INSERT INTO media_assets (
                    code, asset_kind, media_type, url, mime_type,
                    width_px, height_px, duration_sec, size_bytes,
                    aspect_ratio, alt_text, source_type, generator_tool,
                    template_id, prompt_used, status, is_public,
                    created_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    'ai_generated', %s, %s, %s, %s, %s, %s
                )
                RETURNING *
                """,
                (
                    req.asset_code,
                    brief_row["target_asset_kind"],
                    req.media_type,
                    req.url,
                    req.mime_type,
                    req.width_px,
                    req.height_px,
                    req.duration_sec,
                    req.size_bytes,
                    req.aspect_ratio,
                    req.alt_text or brief_row["title"],
                    brief_row["generator_tool"],
                    brief_row["template_id"],
                    req.prompt_used,
                    asset_status,
                    effective_public,
                    actor["id"],
                ),
            )
            asset_row = cur.fetchone()
            result_asset_id = int(asset_row["id"])

            # 3. Записуємо явні зв'язки родоводу (+ source_asset_id брифу за наявності)
            links_to_insert: list[tuple[int, str, str]] = [
                (lnk.source_asset_id, lnk.relation_role, lnk.notes)
                for lnk in req.source_links
            ]
            if brief_row["source_asset_id"] is not None:
                src_id = int(brief_row["source_asset_id"])
                default_role = (
                    "base_scene_frame"
                    if brief_row["target_asset_kind"] == "video_loop"
                    else "base_full_look"
                )
                if not any(s_id == src_id for s_id, _, _ in links_to_insert):
                    links_to_insert.append(
                        (src_id, default_role, "Базовий асет із брифу")
                    )

            for src_id, rel_role, note in links_to_insert:
                if src_id == result_asset_id:
                    continue
                cur.execute("SELECT id FROM media_assets WHERE id = %s", (src_id,))
                if cur.fetchone() is None:
                    raise NotFoundError(f"Вихідний асет #{src_id} не знайдено")
                cur.execute(
                    """
                    INSERT INTO media_asset_sources (
                        target_asset_id, source_asset_id, relation_role, notes
                    )
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (target_asset_id, source_asset_id, relation_role)
                        DO NOTHING
                    """,
                    (result_asset_id, src_id, rel_role, note),
                )

            # 4. Авто-прив'язка з RBAC-перевіркою live-сутностей і забороною private://
            attached_to: str | None = None
            kind = brief_row["target_asset_kind"]
            if req.auto_attach:
                if kind == "model_full_look" and brief_row["model_look_id"] is not None:
                    if req.url.startswith("private://"):
                        raise StoreError(
                            "Фулл-лук моделі не може посилатися на приватний URL"
                        )
                    cur.execute(
                        "SELECT id, status FROM model_looks WHERE id = %s FOR UPDATE",
                        (brief_row["model_look_id"],),
                    )
                    lk_target = cur.fetchone()
                    if lk_target is None:
                        raise NotFoundError("Цільовий фулл-лук моделі не знайдено")
                    if not is_admin and lk_target["status"] in (
                        "published",
                        "archived",
                    ):
                        raise ForbiddenError(
                            "Оновлювати фото опублікованого фулл-лука може лише адмін"
                        )
                    cur.execute(
                        """
                        UPDATE model_looks
                        SET full_look_asset_id = %s,
                            status = CASE
                                WHEN status = 'draft' THEN 'ready'
                                ELSE status
                            END,
                            updated_at = now()
                        WHERE id = %s
                        """,
                        (result_asset_id, brief_row["model_look_id"]),
                    )
                    attached_to = f"model_look:{brief_row['model_look_id']}"
                elif (
                    kind in ("product_studio", "product_detail", "product_on_model")
                    and brief_row["product_id"] is not None
                ):
                    if req.url.startswith("private://"):
                        raise StoreError("Зображення товару не може мати приватний URL")
                    cur.execute(
                        "SELECT id, status FROM products WHERE id = %s FOR UPDATE",
                        (brief_row["product_id"],),
                    )
                    prod_target = cur.fetchone()
                    if prod_target is None:
                        raise NotFoundError("Цільовий товар не знайдено")
                    if not is_admin and prod_target["status"] in (
                        "published",
                        "archived",
                    ):
                        raise ForbiddenError(
                            "Додавати фото до опублікованого товару може лише адмін"
                        )
                    if kind == "product_studio":
                        cur.execute(
                            """
                            SELECT p.slug
                            FROM product_images pi
                            JOIN products p ON p.id = pi.product_id
                            WHERE pi.url = %s
                              AND pi.image_role = 'product_studio'
                              AND pi.product_id <> %s
                              AND p.status = 'published'
                            LIMIT 1
                            """,
                            (req.url, brief_row["product_id"]),
                        )
                        owner_prod = cur.fetchone()
                        if owner_prod is not None:
                            raise ConflictError(
                                "Це студійне фото вже належить опублікованому "
                                f"товару «{owner_prod['slug']}» (1 товар = 1 пакшот)"
                            )
                    elif (
                        kind == "product_on_model"
                        and brief_row["model_look_id"] is not None
                    ):
                        cur.execute(
                            """
                            SELECT is_visible_on_photo
                            FROM model_look_items
                            WHERE model_look_id = %s AND product_id = %s
                            """,
                            (brief_row["model_look_id"], brief_row["product_id"]),
                        )
                        vis_row = cur.fetchone()
                        if vis_row is None or not vis_row["is_visible_on_photo"]:
                            raise StoreError(
                                "Цей товар не позначений як видимий "
                                "(is_visible_on_photo=TRUE) у вказаному фулл-луці"
                            )

                    cur.execute(
                        """
                        SELECT COUNT(*) AS cnt
                        FROM product_images
                        WHERE product_id = %s
                          AND is_primary = TRUE
                        """,
                        (brief_row["product_id"],),
                    )
                    has_primary = int(cur.fetchone()["cnt"]) > 0
                    should_be_primary = (kind == "product_studio") and (not has_primary)
                    src_look_id = (
                        brief_row["model_look_id"]
                        if kind == "product_on_model"
                        else None
                    )
                    cur.execute(
                        """
                        INSERT INTO product_images (
                            product_id, variant_id, url, sort_order, is_primary,
                            media_asset_id, image_role, model_id, source_model_look_id
                        )
                        VALUES (
                            %s,
                            NULL,
                            %s,
                            COALESCE(
                                (
                                    SELECT MAX(sort_order)
                                    FROM product_images
                                    WHERE product_id = %s
                                ),
                                -1
                            ) + 1,
                            %s,
                            %s,
                            %s,
                            %s,
                            %s
                        )
                        """,
                        (
                            brief_row["product_id"],
                            req.url,
                            brief_row["product_id"],
                            should_be_primary,
                            result_asset_id,
                            kind,
                            brief_row["model_id"],
                            src_look_id,
                        ),
                    )
                    attached_to = f"product:{brief_row['product_id']}"
                elif (
                    kind in ("editorial_scene", "video_loop")
                    and brief_row["lookbook_id"] is not None
                ):
                    if req.url.startswith("private://"):
                        raise StoreError(
                            "Сцена або відео Lookbook не можуть мати приватний URL"
                        )
                    cur.execute(
                        """
                        SELECT lb.id, c.status AS col_status
                        FROM lookbooks lb
                        JOIN collections c ON c.id = lb.collection_id
                        WHERE lb.id = %s
                        FOR UPDATE OF lb
                        """,
                        (brief_row["lookbook_id"],),
                    )
                    lb_target = cur.fetchone()
                    if lb_target is None:
                        raise NotFoundError("Цільову сцену Lookbook не знайдено")
                    if not is_admin and lb_target["col_status"] in (
                        "published",
                        "archived",
                    ):
                        raise ForbiddenError(
                            "Оновлювати опубліковану сцену Lookbook може лише адмін"
                        )
                    if kind == "editorial_scene":
                        cur.execute(
                            """
                            UPDATE lookbooks
                            SET image_url = %s, media_asset_id = %s
                            WHERE id = %s
                            """,
                            (req.url, result_asset_id, brief_row["lookbook_id"]),
                        )
                        attached_to = f"lookbook:{brief_row['lookbook_id']}"
                    else:
                        cur.execute(
                            """
                            UPDATE lookbooks
                            SET video_asset_id = %s
                            WHERE id = %s
                            """,
                            (result_asset_id, brief_row["lookbook_id"]),
                        )
                        attached_to = f"lookbook_video:{brief_row['lookbook_id']}"

            # 5. Закриваємо бриф і фіксуємо аудит
            cur.execute(
                """
                UPDATE media_production_briefs
                SET status = 'completed',
                    result_asset_id = %s,
                    completed_at = now(),
                    updated_at = now()
                WHERE id = %s
                RETURNING *
                """,
                (result_asset_id, brief_id),
            )
            completed_row = cur.fetchone()
            completed_row["template_code"] = brief_row["template_code"]
            completed_row["result_asset_url"] = req.url

            sources_map, deriv_map = _load_asset_lineage(cur, [result_asset_id])
            asset_out = _format_asset(asset_row)
            asset_out["sources"] = sources_map.get(result_asset_id, [])
            asset_out["derivatives"] = deriv_map.get(result_asset_id, [])

            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_brief.complete",
                entity_type="media_brief",
                entity_id=brief_id,
                before_state={"status": brief_row["status"]},
                after_state={
                    "status": "completed",
                    "result_asset_id": result_asset_id,
                    "attached_to": attached_to,
                },
            )
            return {
                "brief": _format_brief(completed_row),
                "asset": asset_out,
                "attached_to": attached_to,
            }
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Медіа-асет із таким кодом або URL уже існує в DAM"
        ) from err


def get_collection_readiness(collection_id: int) -> dict[str, Any]:
    """Зібрати живу виробничу дошку готовності дропу прямо з PostgreSQL."""
    with get_connection() as conn, conn.cursor() as cur:
        # 1. Завантажуємо колекцію
        cur.execute(
            """
            SELECT id, code, slug, title, season, status, cover_image_url,
                   cover_media_asset_id
            FROM collections
            WHERE id = %s
            """,
            (collection_id,),
        )
        col = cur.fetchone()
        if col is None:
            raise NotFoundError("Колекцію не знайдено")

        # 2. Завантажуємо товари колекції та наявність їхніх студійних карток і SKU
        cur.execute(
            """
            SELECT p.id, p.slug, p.name, p.status,
                   COUNT(DISTINCT pv.id) FILTER (WHERE pv.is_active = TRUE)
                       AS active_variants,
                   COUNT(DISTINCT pi.id) AS total_images,
                   COUNT(DISTINCT pi.id) FILTER (
                       WHERE pi.image_role = 'product_studio'
                   ) AS studio_images
            FROM collection_products cp
            JOIN products p ON p.id = cp.product_id
            LEFT JOIN product_variants pv ON pv.product_id = p.id
            LEFT JOIN product_images pi ON pi.product_id = p.id
            WHERE cp.collection_id = %s
            GROUP BY p.id, cp.sort_order
            ORDER BY cp.sort_order, p.id
            """,
            (collection_id,),
        )
        prod_rows = cur.fetchall()

        # 3. Завантажуємо фулл-луки моделей колекції та кількість речей у кожному
        cur.execute(
            """
            SELECT ml.id, ml.code, ml.title, ml.status, ml.full_look_asset_id,
                   bm.id AS model_id, bm.code AS model_code,
                   bm.display_name AS model_name,
                   ma.url AS full_look_url,
                   COUNT(DISTINCT mli.id) AS items_count
            FROM model_looks ml
            JOIN brand_models bm ON bm.id = ml.model_id
            LEFT JOIN media_assets ma ON ma.id = ml.full_look_asset_id
            LEFT JOIN model_look_items mli ON mli.model_look_id = ml.id
            WHERE ml.collection_id = %s
            GROUP BY ml.id, bm.id, ma.url
            ORDER BY ml.sort_order, ml.id
            """,
            (collection_id,),
        )
        look_rows = cur.fetchall()

        # 4. Завантажуємо дизайнерські сцени Lookbook і їхні хотспоти
        cur.execute(
            """
            SELECT lb.id, lb.code, lb.title, lb.image_url, lb.media_asset_id,
                   lb.video_asset_id, lb.is_active,
                   COUNT(DISTINCT ls.id) AS subjects_count
            FROM lookbooks lb
            LEFT JOIN lookbook_subjects ls ON ls.lookbook_id = lb.id
            WHERE lb.collection_id = %s
            GROUP BY lb.id
            ORDER BY lb.sort_order, lb.id
            """,
            (collection_id,),
        )
        scene_rows = cur.fetchall()

        # 5. Завантажуємо виробничі бріфи колекції
        cur.execute(
            """
            SELECT b.*, t.code AS template_code, ra.url AS result_asset_url
            FROM media_production_briefs b
            JOIN media_templates t ON t.id = b.template_id
            LEFT JOIN media_assets ra ON ra.id = b.result_asset_id
            WHERE b.collection_id = %s
            ORDER BY b.created_at DESC, b.id DESC
            """,
            (collection_id,),
        )
        briefs = [_format_brief(r) for r in cur.fetchall()]

        # 6. Формуємо точний список прогалин (missing_items) та зведення готовності
        missing_items: list[dict[str, Any]] = []
        products_out: list[dict[str, Any]] = []
        for p in prod_rows:
            has_studio = int(p["studio_images"]) > 0
            has_sku = int(p["active_variants"]) > 0
            if not has_studio:
                missing_items.append(
                    {
                        "kind": "missing_product_studio",
                        "entity_type": "product",
                        "entity_id": int(p["id"]),
                        "code": p["slug"],
                        "label": f"Бракує студійної картки товару: {p['name']}",
                    }
                )
            if not has_sku:
                missing_items.append(
                    {
                        "kind": "missing_product_sku",
                        "entity_type": "product",
                        "entity_id": int(p["id"]),
                        "code": p["slug"],
                        "label": f"Бракує активних SKU для товару: {p['name']}",
                    }
                )
            products_out.append(
                {
                    "id": int(p["id"]),
                    "slug": p["slug"],
                    "name": p["name"],
                    "status": p["status"],
                    "active_variants": int(p["active_variants"]),
                    "total_images": int(p["total_images"]),
                    "has_studio_image": has_studio,
                }
            )

        looks_out: list[dict[str, Any]] = []
        for lk in look_rows:
            has_photo = lk["full_look_asset_id"] is not None
            if not has_photo:
                missing_items.append(
                    {
                        "kind": "missing_model_full_look",
                        "entity_type": "model_look",
                        "entity_id": int(lk["id"]),
                        "code": lk["code"],
                        "label": (
                            f"Бракує фулл-лук фото для {lk['code']} "
                            f"({lk['model_name']})"
                        ),
                    }
                )
            looks_out.append(
                {
                    "id": int(lk["id"]),
                    "code": lk["code"],
                    "title": lk["title"],
                    "status": lk["status"],
                    "model_id": int(lk["model_id"]),
                    "model_code": lk["model_code"],
                    "model_name": lk["model_name"],
                    "has_full_look_photo": has_photo,
                    "full_look_url": lk["full_look_url"],
                    "items_count": int(lk["items_count"]),
                }
            )

        scenes_out = [
            {
                "id": int(s["id"]),
                "code": s["code"],
                "title": s["title"],
                "image_url": s["image_url"],
                "has_media_asset": s["media_asset_id"] is not None,
                "has_video_loop": s["video_asset_id"] is not None,
                "subjects_count": int(s["subjects_count"]),
                "is_active": bool(s["is_active"]),
            }
            for s in scene_rows
        ]

        return {
            "collection": {
                "id": int(col["id"]),
                "code": col["code"],
                "slug": col["slug"],
                "title": col["title"],
                "season": col["season"],
                "status": col["status"],
                "has_cover_asset": col["cover_media_asset_id"] is not None,
            },
            "summary": {
                "products_total": len(products_out),
                "products_with_studio_photo": sum(
                    1 for p in products_out if p["has_studio_image"]
                ),
                "model_looks_total": len(looks_out),
                "model_looks_with_photo": sum(
                    1 for lk in looks_out if lk["has_full_look_photo"]
                ),
                "editorial_scenes_total": len(scenes_out),
                "briefs_open": sum(
                    1 for b in briefs if b["status"] in ("queued", "in_progress")
                ),
                "briefs_completed": sum(
                    1 for b in briefs if b["status"] == "completed"
                ),
                "is_ready_to_publish": len(missing_items) == 0
                and len(products_out) > 0,
            },
            "products": products_out,
            "model_looks": looks_out,
            "editorial_scenes": scenes_out,
            "briefs": briefs,
            "missing_items": missing_items,
        }


def plan_collection_briefs(
    collection_id: int,
    actor: dict[str, Any],
) -> dict[str, Any]:
    """Ідемпотентно створити чергу брифів (product_studio -> model_full_look) дропу."""
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        # 1. Перевіряємо колекцію та підтягуємо активні шаблони за типами
        cur.execute(
            "SELECT id, code, title FROM collections WHERE id = %s",
            (collection_id,),
        )
        col = cur.fetchone()
        if col is None:
            raise NotFoundError("Колекцію не знайдено")

        cur.execute(
            """
            SELECT DISTINCT ON (target_asset_kind) id, code, target_asset_kind
            FROM media_templates
            WHERE is_active = TRUE
            ORDER BY target_asset_kind, id ASC
            """
        )
        tpl_by_kind = {row["target_asset_kind"]: row for row in cur.fetchall()}

        created_briefs: list[dict[str, Any]] = []
        skipped_existing = 0

        # 2. Етап 1 залежностей: створюємо бріфи product_studio для товарів без фото
        prod_tpl = tpl_by_kind.get("product_studio")
        if prod_tpl is not None:
            cur.execute(
                """
                SELECT p.id, p.slug, p.name
                FROM collection_products cp
                JOIN products p ON p.id = cp.product_id
                WHERE cp.collection_id = %s
                  AND NOT EXISTS (
                      SELECT 1 FROM product_images pi
                      WHERE pi.product_id = p.id
                        AND pi.image_role = 'product_studio'
                  )
                ORDER BY cp.sort_order, p.id
                """,
                (collection_id,),
            )
            for prod in cur.fetchall():
                cur.execute(
                    """
                    SELECT 1 FROM media_production_briefs
                    WHERE product_id = %s
                      AND target_asset_kind = 'product_studio'
                      AND status IN ('queued', 'in_progress')
                    """,
                    (prod["id"],),
                )
                if cur.fetchone() is not None:
                    skipped_existing += 1
                    continue
                b_code = f"BRF-{col['code']}-P{prod['id']}"[:64]
                cur.execute(
                    """
                    INSERT INTO media_production_briefs (
                        code, title, template_id, target_asset_kind,
                        collection_id, product_id, status, created_by_user_id, notes
                    )
                    VALUES (%s, %s, %s, 'product_studio', %s, %s, 'queued', %s, %s)
                    ON CONFLICT (code) DO NOTHING
                    RETURNING *
                    """,
                    (
                        b_code,
                        f"Студійна картка: {prod['name']}",
                        prod_tpl["id"],
                        collection_id,
                        prod["id"],
                        actor["id"],
                        "Автоматично створено планувальником дропу (Етап 1: товари).",
                    ),
                )
                row = cur.fetchone()
                if row is not None:
                    row["template_code"] = prod_tpl["code"]
                    row["result_asset_url"] = None
                    created_briefs.append(_format_brief(row))
                else:
                    skipped_existing += 1

        # 3. Етап 2 залежностей: створюємо бріфи model_full_look для луків без фото
        look_tpl = tpl_by_kind.get("model_full_look")
        if look_tpl is not None:
            cur.execute(
                """
                SELECT ml.id, ml.code, ml.title, ml.model_id
                FROM model_looks ml
                WHERE ml.collection_id = %s
                  AND ml.full_look_asset_id IS NULL
                  AND ml.status <> 'archived'
                ORDER BY ml.sort_order, ml.id
                """,
                (collection_id,),
            )
            for lk in cur.fetchall():
                cur.execute(
                    """
                    SELECT 1 FROM media_production_briefs
                    WHERE model_look_id = %s
                      AND target_asset_kind = 'model_full_look'
                      AND status IN ('queued', 'in_progress')
                    """,
                    (lk["id"],),
                )
                if cur.fetchone() is not None:
                    skipped_existing += 1
                    continue
                b_code = f"BRF-{col['code']}-L{lk['id']}"[:64]
                cur.execute(
                    """
                    INSERT INTO media_production_briefs (
                        code, title, template_id, target_asset_kind,
                        collection_id, model_id, model_look_id,
                        status, created_by_user_id, notes
                    )
                    VALUES (%s, %s, %s, 'model_full_look', %s, %s, %s, 'queued', %s, %s)
                    ON CONFLICT (code) DO NOTHING
                    RETURNING *
                    """,
                    (
                        b_code,
                        f"Фулл-лук моделі: {lk['title']}",
                        look_tpl["id"],
                        collection_id,
                        lk["model_id"],
                        lk["id"],
                        actor["id"],
                        "Створено планувальником дропу (Етап 2: фулл-луки).",
                    ),
                )
                row = cur.fetchone()
                if row is not None:
                    row["template_code"] = look_tpl["code"]
                    row["result_asset_url"] = None
                    created_briefs.append(_format_brief(row))
                else:
                    skipped_existing += 1

        if created_briefs:
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_brief.plan_collection",
                entity_type="collection",
                entity_id=collection_id,
                before_state=None,
                after_state={
                    "created_count": len(created_briefs),
                    "skipped_existing": skipped_existing,
                },
            )

        return {
            "collection_id": collection_id,
            "created_briefs": created_briefs,
            "created_count": len(created_briefs),
            "skipped_existing": skipped_existing,
        }


def publish_collection_creative_in_tx(
    cur: Any,
    collection_id: int,
    actor_user_id: int,
) -> dict[str, int]:
    """У межах TX publish_collection перевести готові фулл-луки й медіа у published."""
    # 1. Публікуємо model_looks колекції з full_look_asset_id у статусі ready
    cur.execute(
        """
        UPDATE model_looks
        SET status = 'published', updated_at = now()
        WHERE collection_id = %s
          AND status = 'ready'
          AND full_look_asset_id IS NOT NULL
        RETURNING id, full_look_asset_id
        """,
        (collection_id,),
    )
    published_looks = cur.fetchall()
    look_asset_ids = [
        int(row["full_look_asset_id"])
        for row in published_looks
        if row["full_look_asset_id"] is not None
    ]

    # 2. Збираємо всі пов'язані асети товарів, сцен та фулл-луків колекції
    cur.execute(
        """
        SELECT DISTINCT media_asset_id
        FROM (
            SELECT pi.media_asset_id
            FROM collection_products cp
            JOIN product_images pi ON pi.product_id = cp.product_id
            WHERE cp.collection_id = %s AND pi.media_asset_id IS NOT NULL
            UNION
            SELECT lb.media_asset_id
            FROM lookbooks lb
            WHERE lb.collection_id = %s AND lb.media_asset_id IS NOT NULL
            UNION
            SELECT lb.video_asset_id AS media_asset_id
            FROM lookbooks lb
            WHERE lb.collection_id = %s AND lb.video_asset_id IS NOT NULL
            UNION
            SELECT cover_media_asset_id AS media_asset_id
            FROM collections
            WHERE id = %s AND cover_media_asset_id IS NOT NULL
        ) AS col_assets
        """,
        (collection_id, collection_id, collection_id, collection_id),
    )
    asset_ids = list(
        set(look_asset_ids) | {int(r["media_asset_id"]) for r in cur.fetchall()}
    )

    published_assets_count = 0
    if asset_ids:
        cur.execute(
            """
            UPDATE media_assets
            SET status = 'published',
                approved_by_user_id = COALESCE(approved_by_user_id, %s),
                updated_at = now()
            WHERE id = ANY(%s)
              AND status IN ('draft', 'ready')
              AND is_public = TRUE
            """,
            (actor_user_id, asset_ids),
        )
        published_assets_count = cur.rowcount

    return {
        "published_looks_count": len(published_looks),
        "published_assets_count": published_assets_count,
    }


def ingest_media_asset_atomically(
    actor: dict[str, Any],
    *,
    asset_req: MediaAssetCreate,
    model_id: int | None = None,
    reference_role: str | None = None,
    model_look_id: int | None = None,
    product_id: int | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Атомарно зареєструвати прийнятий із inbox асет і прив'язати його в одній TX."""
    is_admin = actor.get("role") == "admin"
    attached: list[str] = []
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1. Вставляємо новий запис у media_assets
            cur.execute(
                """
                INSERT INTO media_assets (
                    code, asset_kind, media_type, url, mime_type,
                    size_bytes, alt_text, source_type, prompt_used,
                    status, is_public, created_by_user_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    asset_req.code,
                    asset_req.asset_kind,
                    asset_req.media_type,
                    asset_req.url,
                    asset_req.mime_type,
                    asset_req.size_bytes,
                    asset_req.alt_text,
                    asset_req.source_type,
                    asset_req.prompt_used,
                    asset_req.status,
                    asset_req.is_public,
                    actor["id"],
                ),
            )
            saved_asset = cur.fetchone()
            asset_id = int(saved_asset["id"])

            # 2. Опційно прив'язуємо референс до картки моделі
            if model_id is not None and reference_role is not None:
                cur.execute("SELECT id FROM brand_models WHERE id = %s", (model_id,))
                if cur.fetchone() is None:
                    raise NotFoundError("Картку моделі не знайдено")
                cur.execute(
                    """
                    INSERT INTO model_reference_assets (
                        model_id, media_asset_id, reference_role,
                        is_primary, is_public, sort_order, notes
                    )
                    VALUES (%s, %s, %s, FALSE, FALSE, 0, '')
                    """,
                    (model_id, asset_id, reference_role),
                )
                attached.append(f"model_reference:{model_id}")

            # 3. Опційно прив'язуємо фото до фулл-лука моделі з перевіркою RBAC
            if model_look_id is not None:
                if asset_req.url.startswith("private://"):
                    raise StoreError(
                        "Фулл-лук моделі не може використовувати приватний URL"
                    )
                cur.execute(
                    "SELECT id, status FROM model_looks WHERE id = %s FOR UPDATE",
                    (model_look_id,),
                )
                lk = cur.fetchone()
                if lk is None:
                    raise NotFoundError("Фулл-лук моделі не знайдено")
                if not is_admin and lk["status"] in ("published", "archived"):
                    raise ForbiddenError(
                        "Змінювати фото опублікованого фулл-лука може лише адмін"
                    )
                cur.execute(
                    """
                    UPDATE model_looks
                    SET full_look_asset_id = %s,
                        status = CASE
                            WHEN status = 'draft' THEN 'ready'
                            ELSE status
                        END,
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (asset_id, model_look_id),
                )
                attached.append(f"model_look:{model_look_id}")

            # 4. Опційно прив'язуємо зображення до товару з перевіркою RBAC
            if product_id is not None:
                if asset_req.url.startswith("private://"):
                    raise StoreError("Фото товару не може мати приватний URL")
                cur.execute(
                    "SELECT id, status FROM products WHERE id = %s FOR UPDATE",
                    (product_id,),
                )
                prod = cur.fetchone()
                if prod is None:
                    raise NotFoundError("Товар не знайдено")
                if not is_admin and prod["status"] in ("published", "archived"):
                    raise ForbiddenError(
                        "Додавати фото до опублікованого товару може лише адмін"
                    )
                img_role = (
                    asset_req.asset_kind
                    if asset_req.asset_kind
                    in ("product_studio", "product_detail", "product_on_model")
                    else "product_studio"
                )
                cur.execute(
                    "SELECT COUNT(*) AS cnt FROM product_images WHERE product_id = %s",
                    (product_id,),
                )
                has_any = int(cur.fetchone()["cnt"]) > 0
                cur.execute(
                    """
                    INSERT INTO product_images (
                        product_id, variant_id, url, sort_order, is_primary,
                        media_asset_id, image_role, model_id
                    )
                    VALUES (
                        %s,
                        NULL,
                        %s,
                        COALESCE(
                            (
                                SELECT MAX(sort_order)
                                FROM product_images
                                WHERE product_id = %s
                            ),
                            -1
                        ) + 1,
                        %s,
                        %s,
                        %s,
                        %s
                    )
                    """,
                    (
                        product_id,
                        asset_req.url,
                        product_id,
                        not has_any,
                        asset_id,
                        img_role,
                        model_id,
                    ),
                )
                attached.append(f"product:{product_id}")

            # 5. Записуємо аудит прийому з inbox та повертаємо сформований асет
            record_audit_log(
                cur,
                actor_user_id=actor["id"],
                actor_role=actor.get("role"),
                action="media_asset.inbox_ingest",
                entity_type="media_asset",
                entity_id=asset_id,
                before_state=None,
                after_state={
                    "code": asset_req.code,
                    "url": asset_req.url,
                    "attached": attached,
                },
            )
            item = _format_asset(saved_asset)
            item["sources"] = []
            item["derivatives"] = []
            return item, attached
    except psycopg.errors.UniqueViolation as err:
        raise ConflictError(
            "Медіа-асет із таким кодом або URL уже зареєстровано в DAM"
        ) from err
