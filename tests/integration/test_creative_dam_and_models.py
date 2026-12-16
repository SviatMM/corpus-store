"""Інтеграційні тести Домену 2B: DAM, Картки Моделей, Фулл-луки, RBAC і AI-конвеєр."""

import base64
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest

from conftest import asgi_request
from db.connection import get_connection
from services.creative_service import CREATIVE_STORAGE_ROOT, INBOX_DIR

_VALID_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 240
_VALID_WEBP_BYTES = b"RIFF\xf8\x00\x00\x00WEBP" + b"\x00" * 240


def _login(email: str, password: str) -> dict[str, Any]:
    """Авторизуватися через /api/v1/auth/login і повернути payload із JWT."""
    status, _, data = asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Login failed for {email}: {status} {data}"
    assert isinstance(data, dict)
    return data


def _auth(token: str) -> dict[str, str]:
    """Сформувати Bearer-заголовок авторизації."""
    return {"Authorization": f"Bearer {token}"}


def _cleanup_tokens(user_ids: list[int]) -> None:
    """Прибрати тестові refresh_tokens після інтеграційного тесту."""
    if not user_ids:
        return
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM refresh_tokens WHERE user_id = ANY(%s)", (user_ids,))


def test_creative_backfill_seed_models_assets_and_templates() -> None:
    """Backfill засідив MODEL-SVIATOSLAV, 3 моделі LOT 005, 5 шаблонів і всі асети."""
    # 1. Arrange: входимо під creative_producer
    producer = _login("creative.producer@corpusterrae.ua", "creative2026")
    try:
        # 2. Act & Assert: перевіряємо шаблони генерації (5 базових)
        t_st, _, t_data = asgi_request(
            "GET",
            "/api/v1/creative/templates",
            headers=_auth(producer["access_token"]),
        )
        assert t_st == 200
        assert isinstance(t_data, dict)
        tpl_codes = {t["code"] for t in t_data["templates"]}
        assert {
            "tpl-product-studio-white",
            "tpl-model-reference-sheet",
            "tpl-model-full-look",
            "tpl-editorial-scene",
            "tpl-video-loop-lookbook",
        }.issubset(tpl_codes)

        # 3. Перевіряємо картки моделей (MODEL-SVIATOSLAV і 3 моделі LOT 005)
        m_st, _, m_data = asgi_request(
            "GET",
            "/api/v1/creative/models",
            headers=_auth(producer["access_token"]),
        )
        assert m_st == 200
        assert isinstance(m_data, dict)
        by_code = {m["code"]: m for m in m_data["models"]}
        assert "MODEL-SVIATOSLAV" in by_code
        assert by_code["MODEL-SVIATOSLAV"]["slug"] == "sviatoslav"
        assert {"MODEL-EQUUS-01", "MODEL-CAMP-02", "MODEL-COULOIR-03"}.issubset(
            by_code.keys()
        )

        # 4. Перевіряємо DAM-асети (відео, лого SUTURA, фулл-луки, сцени)
        a_st, _, a_data = asgi_request(
            "GET",
            "/api/v1/creative/assets?limit=200",
            headers=_auth(producer["access_token"]),
        )
        assert a_st == 200
        assert isinstance(a_data, dict)
        urls = {a["url"] for a in a_data["assets"]}
        assert "/static/assets/video/ascent-night.mp4" in urls
        assert "/static/assets/images/sutura-logo.webp" in urls
        assert "/static/assets/images/look-07-equus-night.webp" in urls
        assert "/static/assets/images/subject-01-equus-full.webp" in urls

        # 5. Перевіряємо публічні /api/v1/models, /api/v1/looks і збагачений /lookbooks
        pm_st, _, pm_data = asgi_request("GET", "/api/v1/models")
        assert pm_st == 200
        assert isinstance(pm_data, dict)
        pub_models = {m["slug"]: m for m in pm_data["models"]}
        assert "sviatoslav" in pub_models
        assert "equus-rider" in pub_models
        assert "storage/creative/" not in pub_models["sviatoslav"]["bio"]
        # Приватні AI-поля не світяться на публічній вітрині
        assert "appearance_prompt" not in pub_models["equus-rider"]
        assert "flow_character_ref" not in pub_models["equus-rider"]
        # creative_producer не отримує чужий user_email у /creative/models
        assert "user_email" not in by_code["MODEL-SVIATOSLAV"]

        pl_st, _, pl_data = asgi_request("GET", "/api/v1/looks/LOOK-EQUUS-01")
        assert pl_st == 200
        assert isinstance(pl_data, dict)
        look = pl_data["look"]
        assert look["model"]["slug"] == "equus-rider"
        assert len(look["items"]) == 7
        assert len(look["editorial_scenes"]) >= 1
        assert look["editorial_scenes"][0]["code"] == "look-04"
        assert "styling_notes" not in look

        # 6. Перевіряємо збагачення GET /api/v1/products/{slug} блоком model_looks
        pd_st, _, pd_data = asgi_request("GET", "/api/v1/products/calce-light-shell")
        assert pd_st == 200
        assert isinstance(pd_data, dict)
        assert len(pd_data["model_looks"]) >= 1
        assert pd_data["model_looks"][0]["look_code"] == "LOOK-EQUUS-01"
        assert pd_data["model_looks"][0]["model"]["slug"] == "equus-rider"

        # 7. Перевіряємо збагачення GET /api/v1/lookbooks полями model і model_look_code
        lb_st, _, lb_data = asgi_request("GET", "/api/v1/lookbooks")
        assert lb_st == 200
        assert isinstance(lb_data, dict)
        look04 = next(lb for lb in lb_data["lookbooks"] if lb["code"] == "look-04")
        assert look04["subjects"][0]["model_look_code"] == "LOOK-EQUUS-01"
        assert look04["subjects"][0]["model"]["slug"] == "equus-rider"
    finally:
        _cleanup_tokens([producer["user"]["id"]])


def test_six_role_rbac_and_idor_model_profile() -> None:
    """Перевірка 6-рольового RBAC (Separation of Duties) та IDOR-кабінету моделі."""
    producer = _login("creative.producer@corpusterrae.ua", "creative2026")
    model_u = _login("model.talent@corpusterrae.ua", "model2026")
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    client = _login("client@corpusterrae.ua", "corpus2026")
    try:
        # 1. creative_producer не має доступу до замовлень, поставок і цін SKU
        for method, path in (
            ("GET", "/api/v1/admin/orders"),
            ("GET", "/api/v1/supply"),
            ("GET", "/api/v1/studio/overview"),
        ):
            st, _, _ = asgi_request(
                method, path, headers=_auth(producer["access_token"])
            )
            assert st == 403, f"Expected 403 for creative_producer on {path}, got {st}"

        # 2. creative_producer не може створювати published асет чи прив'язувати user_id
        pub_st, _, _ = asgi_request(
            "POST",
            "/api/v1/creative/assets",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"unauth-pub-{uuid.uuid4().hex[:6]}",
                "asset_kind": "product_studio",
                "url": (
                    f"/static/assets/media/products/unauth-{uuid.uuid4().hex[:6]}.webp"
                ),
                "status": "published",
            },
        )
        assert pub_st == 403

        hijack_st, _, _ = asgi_request(
            "POST",
            "/api/v1/creative/models",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"HIJ-{uuid.uuid4().hex[:6]}",
                "slug": f"hij-{uuid.uuid4().hex[:6]}",
                "display_name": "Unauthorized Bind",
                "user_id": client["user"]["id"],
            },
        )
        assert hijack_st == 403

        # 3. merchandiser має read-only 200 у Creative, але 403 на мутації
        mr_st, _, _ = asgi_request(
            "GET", "/api/v1/creative/overview", headers=_auth(merch["access_token"])
        )
        assert mr_st == 200
        mw_st, _, _ = asgi_request(
            "POST",
            "/api/v1/creative/models",
            headers=_auth(merch["access_token"]),
            body={
                "code": f"MERCH-{uuid.uuid4().hex[:6]}",
                "slug": f"merch-{uuid.uuid4().hex[:6]}",
                "display_name": "Forbidden Model",
            },
        )
        assert mw_st == 403

        # 4. model бачить лише /api/v1/me/model-profile і отримує 403 у Creative
        mp_st, _, mp_data = asgi_request(
            "GET",
            "/api/v1/me/model-profile",
            headers=_auth(model_u["access_token"]),
        )
        assert mp_st == 200
        assert isinstance(mp_data, dict)
        assert mp_data["model"]["code"] == "MODEL-EQUUS-01"

        mf_st, _, _ = asgi_request(
            "GET",
            "/api/v1/creative/models",
            headers=_auth(model_u["access_token"]),
        )
        assert mf_st == 403

        # 5. customer без картки моделі отримує 404 на /api/v1/me/model-profile
        cp_st, _, _ = asgi_request(
            "GET",
            "/api/v1/me/model-profile",
            headers=_auth(client["access_token"]),
        )
        assert cp_st == 404
    finally:
        _cleanup_tokens(
            [
                producer["user"]["id"],
                model_u["user"]["id"],
                merch["user"]["id"],
                client["user"]["id"],
            ]
        )


def test_end_to_end_drop_pipeline_inbox_render_packet_complete_and_publish() -> None:
    """Повний E2E цикл дропу: draft -> inbox -> plan -> render-packet -> publish."""
    producer = _login("creative.producer@corpusterrae.ua", "creative2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    client = _login("client@corpusterrae.ua", "corpus2026")

    tag = uuid.uuid4().hex[:8]
    created_files: list[Path] = []
    created_col_id: int | None = None
    created_prod_id: int | None = None
    created_model_id: int | None = None
    created_look_id: int | None = None
    created_brief_ids: list[int] = []
    created_asset_ids: list[int] = []

    try:
        # 1. Адмін створює draft-колекцію та draft-товар без фото (план дропу)
        c_st, _, c_data = asgi_request(
            "POST",
            "/api/v1/studio/collections",
            headers=_auth(admin["access_token"]),
            body={
                "code": f"LOT-T-{tag[:4].upper()}",
                "slug": f"lot-test-{tag}",
                "title": f"LOT TEST · {tag.upper()}",
                "season": "AW27",
            },
        )
        assert c_st == 201, f"Collection create failed: {c_data}"
        assert isinstance(c_data, dict)
        created_col_id = int(c_data["collection"]["id"])

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM categories WHERE slug = 'outerwear' LIMIT 1")
            cat_id = int(cur.fetchone()["id"])

        p_st, _, p_data = asgi_request(
            "POST",
            "/api/v1/studio/products",
            headers=_auth(admin["access_token"]),
            body={
                "category_id": cat_id,
                "slug": f"obsidian-jacket-{tag}",
                "name": f"Куртка Obsidian {tag}",
                "description": "Тестова куртка для конвеєра генерації дропу",
                "collection_ids": [created_col_id],
                "variants": [
                    {
                        "sku": f"CT-OBS-{tag.upper()}-L",
                        "size": "L",
                        "color": "Обсидіан",
                        "weight_grams": 650,
                        "price": str(Decimal("15900.00")),
                    }
                ],
            },
        )
        assert p_st == 201, f"Product create failed: {p_data}"
        assert isinstance(p_data, dict)
        created_prod_id = int(p_data["product"]["id"])
        variant_id = int(p_data["product"]["variants"][0]["id"])

        # 2. creative_producer створює картку моделі й приймає референс з inbox/
        m_st, _, m_data = asgi_request(
            "POST",
            "/api/v1/creative/models",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"MDL-{tag.upper()}",
                "slug": f"model-{tag}",
                "display_name": f"Тестова Модель {tag}",
                "gender_presentation": "male",
                "height_cm": 185,
                "default_top_size": "L",
                "appearance_prompt": "Athletic 185cm model, sharp studio cheekbones",
            },
        )
        assert m_st == 201, f"Model create failed: {m_data}"
        assert isinstance(m_data, dict)
        created_model_id = int(m_data["model"]["id"])
        model_slug = m_data["model"]["slug"]

        INBOX_DIR.mkdir(parents=True, exist_ok=True)
        inbox_name = f"raw-ref-{tag}.png"
        inbox_file = INBOX_DIR / inbox_name
        inbox_file.write_bytes(_VALID_PNG_BYTES)
        created_files.append(inbox_file)

        inb_list_st, _, inb_list = asgi_request(
            "GET", "/api/v1/creative/inbox", headers=_auth(producer["access_token"])
        )
        assert inb_list_st == 200
        assert any(f["filename"] == inbox_name for f in inb_list["files"])

        ing_st, _, ing_data = asgi_request(
            "POST",
            "/api/v1/creative/inbox/ingest",
            headers=_auth(producer["access_token"]),
            body={
                "inbox_filename": inbox_name,
                "asset_code": f"ref-face-{tag}",
                "asset_kind": "model_reference",
                "visibility": "private",
                "target_filename": f"face-front-{tag}.png",
                "model_id": created_model_id,
                "reference_role": "face_front",
            },
        )
        assert ing_st == 201, f"Inbox ingest failed: {ing_data}"
        assert isinstance(ing_data, dict)
        ref_asset_id = int(ing_data["asset"]["id"])
        created_asset_ids.append(ref_asset_id)
        assert ing_data["asset"]["url"].startswith(
            f"private://creative/models/{model_slug}/references/"
        )
        assert ing_data["asset"]["is_public"] is False
        assert not inbox_file.exists()
        priv_file = (
            CREATIVE_STORAGE_ROOT
            / "models"
            / model_slug
            / "references"
            / f"face-front-{tag}.png"
        )
        assert priv_file.is_file()
        created_files.append(priv_file)

        # Перевіряємо приватний доступ до файлу: producer 200 + no-store, customer 403!
        f_ok_st, f_ok_hdrs, _ = asgi_request(
            "GET",
            f"/api/v1/creative/assets/{ref_asset_id}/file",
            headers=_auth(producer["access_token"]),
        )
        assert f_ok_st == 200
        assert "no-store" in f_ok_hdrs.get("cache-control", "")
        f_deny_st, _, _ = asgi_request(
            "GET",
            f"/api/v1/creative/assets/{ref_asset_id}/file",
            headers=_auth(client["access_token"]),
        )
        assert f_deny_st == 403

        # Перевіряємо атомарний відкат inbox/ingest при неіснуючому model_look_id
        rollback_name = f"raw-rb-{tag}.png"
        rollback_file = INBOX_DIR / rollback_name
        rollback_file.write_bytes(_VALID_PNG_BYTES)
        created_files.append(rollback_file)
        rb_st, _, _ = asgi_request(
            "POST",
            "/api/v1/creative/inbox/ingest",
            headers=_auth(producer["access_token"]),
            body={
                "inbox_filename": rollback_name,
                "asset_code": f"rb-orphan-{tag}",
                "asset_kind": "model_full_look",
                "visibility": "public",
                "model_look_id": 99999999,
            },
        )
        assert rb_st == 404
        assert rollback_file.is_file()
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM media_assets WHERE code = %s",
                (f"rb-orphan-{tag}",),
            )
            assert cur.fetchone() is None

        # 3. Створюємо draft фулл-лук без фото та перевіряємо readiness + plan-briefs
        lk_st, _, lk_data = asgi_request(
            "POST",
            "/api/v1/creative/looks",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"LOOK-{tag.upper()}",
                "title": f"Тестовий фулл-лук {tag}",
                "model_id": created_model_id,
                "collection_id": created_col_id,
                "items": [
                    {
                        "product_id": created_prod_id,
                        "variant_id": variant_id,
                        "layer_group": "shell",
                        "layer_order": 1,
                        "worn_size_note": "На моделі 185 см, розмір L",
                    }
                ],
            },
        )
        assert lk_st == 201, f"Look create failed: {lk_data}"
        assert isinstance(lk_data, dict)
        created_look_id = int(lk_data["look"]["id"])

        # Спроба опублікувати фулл-лук без фото відхиляється (400)
        bad_pub_lk, _, _ = asgi_request(
            "PATCH",
            f"/api/v1/creative/looks/{created_look_id}",
            headers=_auth(admin["access_token"]),
            body={"status": "published"},
        )
        assert bad_pub_lk == 400

        rd_st, _, rd_data = asgi_request(
            "GET",
            f"/api/v1/creative/collections/{created_col_id}/readiness",
            headers=_auth(producer["access_token"]),
        )
        assert rd_st == 200
        assert isinstance(rd_data, dict)
        assert rd_data["summary"]["is_ready_to_publish"] is False
        missing_kinds = {m["kind"] for m in rd_data["missing_items"]}
        assert "missing_product_studio" in missing_kinds
        assert "missing_model_full_look" in missing_kinds

        # Авто-планувальник створює 2 бріфи (товар + фулл-лук) ідемпотентно
        pl_st, _, pl_data = asgi_request(
            "POST",
            f"/api/v1/creative/collections/{created_col_id}/plan-briefs",
            headers=_auth(producer["access_token"]),
        )
        assert pl_st == 201
        assert isinstance(pl_data, dict)
        assert pl_data["created_count"] == 2
        created_brief_ids.extend(b["id"] for b in pl_data["created_briefs"])

        # Повторний виклик plan-briefs не дублює відкриті бріфи
        pl2_st, _, pl2_data = asgi_request(
            "POST",
            f"/api/v1/creative/collections/{created_col_id}/plan-briefs",
            headers=_auth(producer["access_token"]),
        )
        assert pl2_st == 201
        assert pl2_data["created_count"] == 0
        assert pl2_data["skipped_existing"] == 2

        prod_brief = next(
            b
            for b in pl_data["created_briefs"]
            if b["target_asset_kind"] == "product_studio"
        )
        look_brief = next(
            b
            for b in pl_data["created_briefs"]
            if b["target_asset_kind"] == "model_full_look"
        )

        # 4. Завершуємо бриф товару -> авто-прив'язка у product_images
        cp_st, _, cp_data = asgi_request(
            "POST",
            f"/api/v1/creative/briefs/{prod_brief['id']}/complete",
            headers=_auth(producer["access_token"]),
            body={
                "asset_code": f"prod-studio-{tag}",
                "url": f"/static/assets/media/products/ct-obs-{tag}.webp",
                "mime_type": "image/webp",
                "prompt_used": "Studio packshot prompt",
            },
        )
        assert cp_st == 200, f"Product brief complete failed: {cp_data}"
        prod_asset_id = int(cp_data["asset"]["id"])
        created_asset_ids.append(prod_asset_id)
        assert cp_data["attached_to"] == f"product:{created_prod_id}"

        # 5. Отримуємо render-packet для фулл-лука: усі 3 типи інгредієнтів уже є!
        rp_st, _, rp_data = asgi_request(
            "GET",
            f"/api/v1/creative/briefs/{look_brief['id']}/render-packet",
            headers=_auth(producer["access_token"]),
        )
        assert rp_st == 200
        assert isinstance(rp_data, dict)
        assert rp_data["ready_to_generate"] is True
        assert rp_data["missing_ingredients"] == []
        assert f"Тестова Модель {tag}" in rp_data["rendered_prompt"]
        assert f"Куртка Obsidian {tag}" in rp_data["rendered_prompt"]
        ing_ids = {ing["asset_id"] for ing in rp_data["ingredients"]}
        assert ref_asset_id in ing_ids
        assert prod_asset_id in ing_ids

        # 6. Завершуємо бриф фулл-лука з родоводом (model_reference + product_studio)
        cl_st, _, cl_data = asgi_request(
            "POST",
            f"/api/v1/creative/briefs/{look_brief['id']}/complete",
            headers=_auth(producer["access_token"]),
            body={
                "asset_code": f"look-full-{tag}",
                "url": f"/static/assets/media/looks/look-{tag}-full.webp",
                "mime_type": "image/webp",
                "prompt_used": rp_data["rendered_prompt"],
                "source_links": [
                    {
                        "source_asset_id": ref_asset_id,
                        "relation_role": "reference_model",
                    },
                    {
                        "source_asset_id": prod_asset_id,
                        "relation_role": "reference_product",
                    },
                ],
            },
        )
        assert cl_st == 200, f"Look brief complete failed: {cl_data}"
        look_asset_id = int(cl_data["asset"]["id"])
        created_asset_ids.append(look_asset_id)
        assert cl_data["attached_to"] == f"model_look:{created_look_id}"
        assert len(cl_data["asset"]["sources"]) == 2

        # Захист від повторного завершення брифу (409 ConflictError)
        dup_complete_st, _, _ = asgi_request(
            "POST",
            f"/api/v1/creative/briefs/{look_brief['id']}/complete",
            headers=_auth(producer["access_token"]),
            body={
                "asset_code": f"look-dup-{tag}",
                "url": f"/static/assets/media/looks/look-dup-{tag}.webp",
                "mime_type": "image/webp",
            },
        )
        assert dup_complete_st == 409

        # Захист від 2- та 3-вузлового циклічного родоводу (409 ConflictError)
        cyc_st, _, _ = asgi_request(
            "POST",
            f"/api/v1/creative/assets/{ref_asset_id}/sources",
            headers=_auth(producer["access_token"]),
            body={
                "source_asset_id": look_asset_id,
                "relation_role": "reference_style",
            },
        )
        assert cyc_st == 409

        # Створюємо 3-й асет (сцена від look_asset) і пробуємо замкнути A -> B -> C -> A
        sc_st, _, sc_data = asgi_request(
            "POST",
            "/api/v1/creative/assets",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"scene-cyc-{tag}",
                "asset_kind": "editorial_scene",
                "url": f"/static/assets/media/scenes/scene-cyc-{tag}.webp",
            },
        )
        assert sc_st == 201
        scene_cyc_id = int(sc_data["asset"]["id"])
        created_asset_ids.append(scene_cyc_id)
        l3_st, _, _ = asgi_request(
            "POST",
            f"/api/v1/creative/assets/{scene_cyc_id}/sources",
            headers=_auth(producer["access_token"]),
            body={
                "source_asset_id": look_asset_id,
                "relation_role": "base_full_look",
            },
        )
        assert l3_st == 201
        cyc3_st, _, _ = asgi_request(
            "POST",
            f"/api/v1/creative/assets/{ref_asset_id}/sources",
            headers=_auth(producer["access_token"]),
            body={
                "source_asset_id": scene_cyc_id,
                "relation_role": "reference_style",
            },
        )
        assert cyc3_st == 409

        # Перевіряємо готовність: тепер readiness зелений!
        rd2_st, _, rd2_data = asgi_request(
            "GET",
            f"/api/v1/creative/collections/{created_col_id}/readiness",
            headers=_auth(producer["access_token"]),
        )
        assert rd2_st == 200
        assert rd2_data["summary"]["is_ready_to_publish"] is True

        # До релізу фулл-лук НЕ видимий у публічному API
        pre_pub_st, _, _ = asgi_request("GET", f"/api/v1/looks/LOOK-{tag.upper()}")
        assert pre_pub_st == 404

        # 7. Адмін 1 запитом публікує дроп із publish_creative=True
        pub_st, _, pub_data = asgi_request(
            "POST",
            f"/api/v1/studio/collections/{created_col_id}/publish",
            headers=_auth(admin["access_token"]),
            body={"publish_products": True, "publish_creative": True},
        )
        assert pub_st == 200, f"Publish failed: {pub_data}"
        assert pub_data["published_products_count"] == 1
        assert pub_data["published_looks_count"] == 1
        assert pub_data["published_assets_count"] >= 2

        # Після релізу фулл-лук, картка моделі (БЕЗ приватного референсу!) і PDP live!
        live_lk_st, _, live_lk = asgi_request(
            "GET", f"/api/v1/looks/LOOK-{tag.upper()}"
        )
        assert live_lk_st == 200
        assert live_lk["look"]["items"][0]["worn_size_note"] == (
            "На моделі 185 см, розмір L"
        )

        live_mdl_st, _, live_mdl = asgi_request("GET", f"/api/v1/models/{model_slug}")
        assert live_mdl_st == 200
        assert live_mdl["model"]["public_references"] == []
        assert len(live_mdl["model"]["looks"]) == 1

        live_pdp_st, _, live_pdp = asgi_request(
            "GET", f"/api/v1/products/obsidian-jacket-{tag}"
        )
        assert live_pdp_st == 200
        assert len(live_pdp["model_looks"]) == 1
        assert live_pdp["model_looks"][0]["look_code"] == f"LOOK-{tag.upper()}"

        # 8. Перевіряємо пряме завантаження файлу через /api/v1/creative/media/upload
        up_st, _, up_data = asgi_request(
            "POST",
            "/api/v1/creative/media/upload",
            headers=_auth(producer["access_token"]),
            body={
                "filename": f"upload-{tag}.webp",
                "content_type": "image/webp",
                "data_base64": base64.b64encode(_VALID_WEBP_BYTES).decode("ascii"),
                "asset_kind": "product_detail",
                "visibility": "public",
                "code": f"up-detail-{tag}",
            },
        )
        assert up_st == 201, f"Upload failed: {up_data}"
        created_asset_ids.append(int(up_data["asset"]["id"]))
        uploaded_rel = up_data["url"].removeprefix("/static/")
        static_dir = Path(__file__).resolve().parents[2] / "src/static"
        uploaded_path = static_dir / uploaded_rel
        assert uploaded_path.is_file()
        created_files.append(uploaded_path)

        # 9. Defense in Depth: PostgreSQL CHECK блокує video <-> image/webp
        with (
            pytest.raises(psycopg.errors.CheckViolation),
            get_connection() as conn,
            conn.transaction(),
            conn.cursor() as cur,
        ):
            cur.execute(
                """
                INSERT INTO media_assets (code, asset_kind, media_type, url, mime_type)
                VALUES (%s, 'video_loop', 'video', %s, 'image/webp')
                """,
                (f"chk-bad-{tag}", f"/static/assets/video/chk-{tag}.mp4"),
            )
    finally:
        for path in created_files:
            path.unlink(missing_ok=True)
        model_ref_dir = CREATIVE_STORAGE_ROOT / "models" / f"model-{tag}"
        if model_ref_dir.exists():
            for child in sorted(model_ref_dir.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink(missing_ok=True)
                elif child.is_dir():
                    child.rmdir()
            model_ref_dir.rmdir()
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            if created_brief_ids:
                cur.execute(
                    "DELETE FROM media_production_briefs WHERE id = ANY(%s)",
                    (created_brief_ids,),
                )
            if created_look_id is not None:
                cur.execute("DELETE FROM model_looks WHERE id = %s", (created_look_id,))
            if created_model_id is not None:
                cur.execute(
                    "DELETE FROM brand_models WHERE id = %s",
                    (created_model_id,),
                )
            if created_asset_ids:
                cur.execute(
                    "DELETE FROM media_assets WHERE id = ANY(%s)",
                    (created_asset_ids,),
                )
            if created_prod_id is not None:
                cur.execute("DELETE FROM products WHERE id = %s", (created_prod_id,))
            if created_col_id is not None:
                cur.execute(
                    "DELETE FROM collections WHERE id = %s",
                    (created_col_id,),
                )
        _cleanup_tokens(
            [producer["user"]["id"], admin["user"]["id"], client["user"]["id"]]
        )


def _webp_has_alpha(path: Path) -> bool:
    """Перевірити наявність альфа-каналу у заголовку WebP (VP8X/VP8L) без Pillow."""
    data = path.read_bytes()
    if len(data) < 25 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return False
    chunk = data[12:16]
    if chunk == b"VP8X":
        return bool(data[20] & 0x10)
    if chunk == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return bool((bits >> 28) & 1)
    return False


def test_product_media_integrity_unique_transparent_packshots_and_visibility() -> None:
    """Перевірити 1-до-1 прозорі пакошоти, is_visible_on_photo та захист від дублів."""
    producer = _login("creative.producer@corpusterrae.ua", "creative2026")
    static_dir = Path(__file__).resolve().parents[2] / "src" / "static"
    tag = uuid.uuid4().hex[:8]
    created_brief_id: int | None = None
    created_look_id: int | None = None
    created_asset_id: int | None = None
    created_pimg_id: int | None = None

    try:
        # 1. Кожен опублікований товар має унікальний прозорий ct-*.webp пакошот
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT ON (p.id) p.id, p.slug, pi.url
                FROM products p
                JOIN product_images pi
                  ON pi.product_id = p.id
                 AND pi.image_role = 'product_studio'
                WHERE p.status = 'published' AND p.is_active = TRUE
                ORDER BY p.id, pi.is_primary DESC, pi.sort_order, pi.id
                """
            )
            studio_rows = cur.fetchall()
            assert len(studio_rows) >= 35

            seen_urls: dict[str, str] = {}
            for row in studio_rows:
                url = str(row["url"])
                slug = str(row["slug"])
                assert url not in seen_urls, (
                    f"Дубль product_studio {url} між {seen_urls[url]} і {slug}"
                )
                seen_urls[url] = slug
                if url.startswith("/static/assets/images/ct-"):
                    disk_path = static_dir / url.removeprefix("/static/")
                    assert disk_path.is_file(), f"Файл пакошоту відсутній: {disk_path}"
                    assert _webp_has_alpha(disk_path), (
                        f"Пакошот {disk_path.name} без альфа-прозорості (білий фон)"
                    )

            # 2. Перевіряємо cache-control: no-cache для / і статики + asset_version
            st_root, hdr_root, _ = asgi_request("GET", "/")
            assert st_root == 200
            assert hdr_root.get("cache-control") == "no-cache"

            st_cfg, _, cfg_data = asgi_request("GET", "/api/v1/config")
            assert st_cfg == 200
            assert isinstance(cfg_data, dict)
            assert cfg_data.get("asset_version")
            assert cfg_data["asset_version"] != "0"

            st_img, hdr_img, _ = asgi_request(
                "GET", "/static/assets/images/ct-talus-3l-mittens.webp"
            )
            assert st_img == 200
            assert hdr_img.get("cache-control") == "no-cache"

            # 3. Приховані/відсутні шари не лізуть у PDP model_looks та lookbooks
            merino_st, _, merino_data = asgi_request(
                "GET", "/api/v1/products/merino-core-260-top"
            )
            assert merino_st == 200
            assert isinstance(merino_data, dict)
            merino_look_codes = {
                lk["look_code"] for lk in merino_data.get("model_looks", [])
            }
            assert "LOOK-CAMP-02" not in merino_look_codes
            assert "LOOK-COULOIR-03" not in merino_look_codes

            couloir_st, _, couloir_data = asgi_request(
                "GET", "/api/v1/products/couloir-3l-pro-shell"
            )
            assert couloir_st == 200
            assert isinstance(couloir_data, dict)
            couloir_lb_codes = {
                lb["code"] for lb in couloir_data["product"].get("lookbooks", [])
            }
            assert "look-05" not in couloir_lb_codes
            assert "look-06" in couloir_lb_codes
            couloir_ml_codes = {
                lk["look_code"] for lk in couloir_data.get("model_looks", [])
            }
            assert "LOOK-CAMP-02" not in couloir_ml_codes

            # 4. complete_media_brief блокує повторне використання чужого пакошоту (409)
            cur.execute("SELECT id FROM products WHERE slug = 'calce-light-shell'")
            calce_id = int(cur.fetchone()["id"])
            cur.execute(
                """
                SELECT id FROM media_templates WHERE code = 'tpl-product-studio-white'
                """
            )
            tpl_id = int(cur.fetchone()["id"])

        brief_st, _, brief_resp = asgi_request(
            "POST",
            "/api/v1/creative/briefs",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"BRF-DUP-{tag.upper()}",
                "title": "Спроба дубля пакошоту",
                "template_id": tpl_id,
                "product_id": calce_id,
            },
        )
        assert brief_st == 201, f"Brief create failed: {brief_resp}"
        created_brief_id = int(brief_resp["brief"]["id"])

        dup_st, _, dup_resp = asgi_request(
            "POST",
            f"/api/v1/creative/briefs/{created_brief_id}/complete",
            headers=_auth(producer["access_token"]),
            body={
                "asset_code": f"dup-pack-{tag}",
                "url": "/static/assets/images/ct-terroni-shell.webp",
                "auto_attach": True,
            },
        )
        assert dup_st == 409, (
            f"Очікувався 409 на чужий пакошот, отримано {dup_st}: {dup_resp}"
        )

        # 5. Зняття is_visible_on_photo у model_look прибирає застаріле on-model фото
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM brand_models WHERE code = 'MODEL-SVIATOSLAV'")
            model_id = int(cur.fetchone()["id"])
            cur.execute("SELECT id FROM collections WHERE code = 'LOT-001'")
            col_id = int(cur.fetchone()["id"])
            cur.execute("SELECT id FROM products WHERE slug = 'talus-3l-mittens'")
            mittens_id = int(cur.fetchone()["id"])

        asset_st, _, asset_resp = asgi_request(
            "POST",
            "/api/v1/creative/assets",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"vis-look-{tag}",
                "asset_kind": "model_full_look",
                "media_type": "image",
                "url": f"/static/assets/media/looks/vis-{tag}.webp",
                "mime_type": "image/webp",
                "status": "draft",
                "is_public": True,
            },
        )
        assert asset_st == 201, f"Asset create failed: {asset_resp}"
        created_asset_id = int(asset_resp["asset"]["id"])

        lk_st, _, lk_resp = asgi_request(
            "POST",
            "/api/v1/creative/looks",
            headers=_auth(producer["access_token"]),
            body={
                "code": f"LOOK-VIS-{tag.upper()}",
                "title": "Тест видимості речі",
                "model_id": model_id,
                "collection_id": col_id,
                "full_look_asset_id": created_asset_id,
                "status": "draft",
                "items": [
                    {
                        "product_id": mittens_id,
                        "layer_group": "accessories",
                        "layer_order": 1,
                        "is_visible_on_photo": True,
                    }
                ],
            },
        )
        assert lk_st == 201, f"Look create failed: {lk_resp}"
        created_look_id = int(lk_resp["look"]["id"])

        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO product_images (
                    product_id, url, sort_order, is_primary,
                    media_asset_id, image_role, model_id, source_model_look_id
                )
                VALUES (%s, %s, 99, FALSE, %s, 'product_on_model', %s, %s)
                RETURNING id
                """,
                (
                    mittens_id,
                    f"/static/assets/media/looks/vis-{tag}.webp",
                    created_asset_id,
                    model_id,
                    created_look_id,
                ),
            )
            created_pimg_id = int(cur.fetchone()["id"])

        patch_st, _, patch_resp = asgi_request(
            "PATCH",
            f"/api/v1/creative/looks/{created_look_id}",
            headers=_auth(producer["access_token"]),
            body={
                "items": [
                    {
                        "product_id": mittens_id,
                        "layer_group": "accessories",
                        "layer_order": 1,
                        "is_visible_on_photo": False,
                    }
                ]
            },
        )
        assert patch_st == 200, f"Look patch failed: {patch_resp}"
        assert patch_resp["look"]["items"][0]["is_visible_on_photo"] is False

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM product_images WHERE id = %s", (created_pimg_id,)
            )
            assert cur.fetchone() is None, (
                "Застаріле on-model фото мало видалитись при is_visible_on_photo=False"
            )
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            if created_pimg_id is not None:
                cur.execute(
                    "DELETE FROM product_images WHERE id = %s", (created_pimg_id,)
                )
            if created_brief_id is not None:
                cur.execute(
                    "DELETE FROM media_production_briefs WHERE id = %s",
                    (created_brief_id,),
                )
            if created_look_id is not None:
                cur.execute("DELETE FROM model_looks WHERE id = %s", (created_look_id,))
            if created_asset_id is not None:
                cur.execute(
                    "DELETE FROM media_assets WHERE id = %s", (created_asset_id,)
                )
        _cleanup_tokens([producer["user"]["id"]])
