"""Інтеграційні тести пошарового Lookbook LOT 001 · SUTURA і Studio Subjects CRUD."""

import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest

from conftest import asgi_request
from db.connection import get_connection

STATIC_ROOT = Path(__file__).resolve().parents[2] / "src" / "static"
PORTRAIT_01 = "/static/assets/images/subject-01-equus-full.webp"
PORTRAIT_02 = "/static/assets/images/subject-02-camp-full.webp"
VALID_LAYER_GROUPS = {
    "base",
    "mid",
    "shell",
    "insulation",
    "footwear",
    "accessories",
}


def _login(email: str, password: str) -> dict[str, Any]:
    """Авторизуватися через /api/v1/auth/login і повернути payload із токеном."""
    status, _, data = asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Login failed for {email}: {status} {data}"
    assert isinstance(data, dict)
    return data


def _cleanup_tokens(user_ids: list[int]) -> None:
    """Очистити тестові refresh_tokens для переданих користувачів."""
    if not user_ids:
        return
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM refresh_tokens WHERE user_id = ANY(%s)", (user_ids,))


def test_public_lookbooks_return_lot05_subjects_items_and_variants() -> None:
    """Публічний GET /api/v1/lookbooks повертає 6 сцен LOT-001 і subjects для 04–06."""
    # 1. Act: запитуємо публічні активні сцени Lookbook без авторизації
    status, _, data = asgi_request("GET", "/api/v1/lookbooks")

    # 2. Assert: перевіряємо склад сцен 01..06 і повну пошарову структуру 04..06
    assert status == 200
    assert isinstance(data, dict)
    lookbooks = data["lookbooks"]
    assert len(lookbooks) == 6
    by_code = {lb["code"]: lb for lb in lookbooks}

    legacy_codes = (
        "look-01",
        "look-02",
        "look-03",
    )
    for legacy_code in legacy_codes:
        assert legacy_code in by_code
        assert by_code[legacy_code]["collection_slug"] == "lot-001-sutura"
        assert by_code[legacy_code]["subjects"] == []

    expected_scenes = {
        "look-04": (
            "EQUUS-RIDER-01",
            59.0,
            48.0,
            1.45,
            5,
            "subject-01-equus-full.webp",
        ),
        "look-05": (
            "CAMP-ALPINIST-01",
            63.0,
            65.0,
            1.45,
            5,
            "subject-02-camp-full.webp",
        ),
        "look-06": (
            "COULOIR-RIDER-01",
            43.0,
            75.0,
            1.5,
            7,
            "subject-03-couloir-full.webp",
        ),
    }

    assert "stratum-rib-hood" not in by_code["look-03"]["slugs"]
    assert "couloir-3l-pro-shell" not in by_code["look-05"]["slugs"]
    assert "polartec-pyro-fleece" not in by_code["look-05"]["slugs"]
    assert "merino-core-260-top" not in by_code["look-05"]["slugs"]
    assert "merino-core-260-top" not in by_code["look-06"]["slugs"]
    assert "light-tech-mesh-top" not in by_code["look-04"]["slugs"]

    for lb_code, (
        subj_code,
        exp_hx,
        exp_hy,
        exp_zoom,
        exp_items,
        exp_portrait_file,
    ) in expected_scenes.items():
        assert lb_code in by_code
        lb = by_code[lb_code]
        assert lb["collection_slug"] == "lot-001-sutura"
        assert lb["image_url"].startswith("/static/assets/images/")
        assert lb["image_url"].endswith(".webp")
        assert (STATIC_ROOT / lb["image_url"].removeprefix("/static/")).is_file()
        assert len(lb["slugs"]) == exp_items

        subjects = lb["subjects"]
        assert len(subjects) == 1
        subj = subjects[0]
        assert subj["code"] == subj_code
        assert subj["hotspot_x"] == exp_hx
        assert subj["hotspot_y"] == exp_hy
        assert subj["zoom_scale"] == exp_zoom
        expected_portrait = f"/static/assets/images/{exp_portrait_file}"
        assert subj["portrait_image_url"] == expected_portrait
        assert (STATIC_ROOT / expected_portrait.removeprefix("/static/")).is_file()

        items = subj["items"]
        assert len(items) == exp_items
        orders = [item["layer_order"] for item in items]
        assert orders == sorted(orders)

        for item in items:
            assert isinstance(item["id"], int)
            assert isinstance(item["product_id"], int)
            assert isinstance(item["product_slug"], str)
            assert item["product_slug"]
            assert isinstance(item["product_name"], str)
            assert item["product_name"]
            assert isinstance(item["price"], float)
            assert item["price"] > 0
            assert item["layer_group"] in VALID_LAYER_GROUPS
            assert isinstance(item["layer_note"], str)
            assert isinstance(item["image_url"], str)
            assert item["image_url"].endswith(".webp")
            assert (STATIC_ROOT / item["image_url"].removeprefix("/static/")).is_file()

            variants = item["variants"]
            assert len(variants) >= 1
            for var in variants:
                assert set(var.keys()) == {
                    "id",
                    "sku",
                    "size",
                    "color",
                    "available_qty",
                    "price_override",
                }
                assert var["available_qty"] > 0
                assert var["price_override"] is None or isinstance(
                    var["price_override"], float
                )


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"hotspot_x": "100.01"}, 422),
        ({"hotspot_x": "-0.01"}, 422),
        ({"hotspot_y": "105.00"}, 422),
        ({"zoom_scale": "3.01"}, 422),
        ({"zoom_scale": "0.95"}, 422),
        ({"portrait_image_url": "javascript:alert(1)"}, 422),
        (
            {
                "items": [
                    {
                        "product_id": 1,
                        "layer_group": "invalid_layer",
                        "layer_order": 1,
                        "layer_note": "Тест",
                    }
                ]
            },
            422,
        ),
        (
            {
                "items": [
                    {"product_id": 1, "layer_group": "base", "layer_order": 1},
                    {"product_id": 1, "layer_group": "shell", "layer_order": 2},
                ]
            },
            422,
        ),
    ],
)
def test_studio_lookbook_subjects_validation_rejects_invalid_payloads(
    overrides: dict[str, Any],
    expected_status: int,
) -> None:
    """Pydantic DTO блокує вихід hotspot/zoom за межі, невалідний layer_group і XSS."""
    # 1. Arrange: авторизуємося адміністратором і формуємо базовий валідний payload
    admin = _login("admin@corpusterrae.ua", "admin2026")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    admin_id = int(admin["user"]["id"])

    payload: dict[str, Any] = {
        "code": "QA-VAL-01",
        "title": "Тестовий персонаж",
        "portrait_image_url": PORTRAIT_01,
        "hotspot_x": "50.00",
        "hotspot_y": "50.00",
        "zoom_scale": "1.35",
        "sort_order": 1,
        "items": [],
    }
    payload.update(overrides)

    try:
        # 2. Act: надсилаємо невалідний запит на створення персонажа
        status, _, _ = asgi_request(
            "POST",
            "/api/v1/studio/lookbooks/1/subjects",
            headers=admin_headers,
            body=payload,
        )

        # 3. Assert: отримуємо 422 Unprocessable Entity до звернення до БД
        assert status == expected_status
    finally:
        _cleanup_tokens([admin_id])


@pytest.mark.parametrize(
    ("credentials", "expected_status"),
    [
        (None, 401),
        (("client@corpusterrae.ua", "corpus2026"), 403),
        (("lviv.manager@corpusterrae.ua", "manager2026"), 403),
        (("studio.merchandiser@corpusterrae.ua", "studio2026"), 403),
    ],
)
def test_studio_lookbook_subjects_rbac_blocks_unauthorized_roles(
    credentials: tuple[str, str] | None,
    expected_status: int,
) -> None:
    """Анонім, покупець, менеджер і мерчендайзер не можуть змінювати live-персонажів."""
    # 1. Arrange: знаходимо опублікований Lookbook (look-04) і його персонажа
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT lb.id AS lookbook_id, ls.id AS subject_id
            FROM lookbooks lb
            JOIN lookbook_subjects ls ON ls.lookbook_id = lb.id
            WHERE lb.code = 'look-04'
            ORDER BY ls.id
            LIMIT 1
            """
        )
        row = cur.fetchone()
        assert row is not None
        live_lb_id = int(row["lookbook_id"])
        live_subject_id = int(row["subject_id"])

    headers: dict[str, str] | None = None
    user_ids: list[int] = []
    if credentials is not None:
        auth = _login(credentials[0], credentials[1])
        headers = {"Authorization": f"Bearer {auth['access_token']}"}
        user_ids.append(int(auth["user"]["id"]))

    try:
        # 2. Act & Assert: усі 3 операції (POST/PATCH/DELETE) блокуються 401 або 403
        st_post, _, _ = asgi_request(
            "POST",
            f"/api/v1/studio/lookbooks/{live_lb_id}/subjects",
            headers=headers,
            body={
                "code": "QA-RBAC-BLOCK",
                "title": "Заборонений персонаж",
                "portrait_image_url": PORTRAIT_01,
                "hotspot_x": "45.00",
                "hotspot_y": "55.00",
                "zoom_scale": "1.25",
            },
        )
        st_patch, _, _ = asgi_request(
            "PATCH",
            f"/api/v1/studio/lookbooks/subjects/{live_subject_id}",
            headers=headers,
            body={"title": "Неавторизована правка"},
        )
        st_del, _, _ = asgi_request(
            "DELETE",
            f"/api/v1/studio/lookbooks/subjects/{live_subject_id}",
            headers=headers,
        )
        assert st_post == expected_status
        assert st_patch == expected_status
        assert st_del == expected_status
    finally:
        _cleanup_tokens(user_ids)


def test_studio_lookbook_subjects_crud_audit_and_db_checks() -> None:
    """CRUD персонажів (draft для merchandiser, live для admin), аудит і CHECK."""
    # 1. Arrange: авторизуємо merchandiser та admin і беремо 2 опубліковані товари
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    merch_headers = {"Authorization": f"Bearer {merch['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    user_ids = [int(merch["user"]["id"]), int(admin["user"]["id"])]

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id FROM products
            WHERE status = 'published' AND is_active = TRUE
            ORDER BY id
            LIMIT 2
            """
        )
        pub_ids = [int(r["id"]) for r in cur.fetchall()]
        assert len(pub_ids) == 2

        cur.execute("SELECT id FROM lookbooks WHERE code = 'look-04'")
        live_lb_id = int(cur.fetchone()["id"])

    suffix = uuid.uuid4().hex[:8].upper()
    draft_col_id: int | None = None
    draft_lb_id: int | None = None
    created_subject_ids: list[int] = []

    try:
        # 2. Merchandiser створює чернеткову колекцію, Lookbook і персонажа з 1 шаром
        col_st, _, col_data = asgi_request(
            "POST",
            "/api/v1/studio/collections",
            headers=merch_headers,
            body={
                "code": f"QA-L5-{suffix}",
                "slug": f"qa-layer-{suffix.lower()}",
                "title": f"QA Layering {suffix}",
            },
        )
        assert col_st == 201, f"Draft collection failed: {col_data}"
        assert isinstance(col_data, dict)
        draft_col_id = int(col_data["collection"]["id"])

        lb_st, _, lb_data = asgi_request(
            "POST",
            "/api/v1/studio/lookbooks",
            headers=merch_headers,
            body={
                "collection_id": draft_col_id,
                "code": f"QA-LB-{suffix}",
                "title": f"QA Scene {suffix}",
                "image_url": "/static/assets/images/look-07-equus-night.webp",
                "sort_order": 98,
                "product_ids": [pub_ids[0]],
            },
        )
        assert lb_st == 201, f"Draft lookbook failed: {lb_data}"
        assert isinstance(lb_data, dict)
        draft_lb_id = int(lb_data["lookbook"]["id"])
        assert lb_data["lookbook"]["subjects"] == []

        sub_st, _, sub_data = asgi_request(
            "POST",
            f"/api/v1/studio/lookbooks/{draft_lb_id}/subjects",
            headers=merch_headers,
            body={
                "code": f"QA-SUB-{suffix}",
                "title": "QA Персонаж",
                "portrait_image_url": PORTRAIT_01,
                "hotspot_x": "52.50",
                "hotspot_y": "44.25",
                "zoom_scale": "1.40",
                "items": [
                    {
                        "product_id": pub_ids[0],
                        "layer_group": "shell",
                        "layer_order": 1,
                        "layer_note": "Зовнішня оболонка",
                    }
                ],
            },
        )
        assert sub_st == 201, f"Subject create failed: {sub_data}"
        assert isinstance(sub_data, dict)
        subject = sub_data["subject"]
        draft_sub_id = int(subject["id"])
        created_subject_ids.append(draft_sub_id)
        assert subject["code"] == f"QA-SUB-{suffix}"
        assert subject["hotspot_x"] == 52.5
        assert subject["hotspot_y"] == 44.25
        assert subject["zoom_scale"] == 1.4
        assert len(subject["items"]) == 1
        assert subject["items"][0]["product_id"] == pub_ids[0]

        # Дублікат коду персонажа в межах одного Lookbook -> 409
        dup_st, _, _ = asgi_request(
            "POST",
            f"/api/v1/studio/lookbooks/{draft_lb_id}/subjects",
            headers=merch_headers,
            body={
                "code": f"QA-SUB-{suffix}",
                "title": "Дублікат",
                "portrait_image_url": PORTRAIT_01,
                "hotspot_x": "10.00",
                "hotspot_y": "10.00",
                "zoom_scale": "1.20",
            },
        )
        assert dup_st == 409

        # Перевіряємо, що GET /api/v1/studio/overview повертає subjects для Lookbook
        ov_st, _, ov_data = asgi_request(
            "GET",
            "/api/v1/studio/overview",
            headers=merch_headers,
        )
        assert ov_st == 200
        assert isinstance(ov_data, dict)
        draft_lb_ov = next(lb for lb in ov_data["lookbooks"] if lb["id"] == draft_lb_id)
        assert len(draft_lb_ov["subjects"]) == 1
        assert draft_lb_ov["subjects"][0]["id"] == draft_sub_id

        # 3. Merchandiser оновлює координати і пошаровий склад через PATCH
        patch_st, _, patch_data = asgi_request(
            "PATCH",
            f"/api/v1/studio/lookbooks/subjects/{draft_sub_id}",
            headers=merch_headers,
            body={
                "title": "QA Персонаж Оновлений",
                "hotspot_x": "61.00",
                "zoom_scale": "1.65",
                "items": [
                    {
                        "product_id": pub_ids[0],
                        "layer_group": "base",
                        "layer_order": 1,
                        "layer_note": "Перший шар",
                    },
                    {
                        "product_id": pub_ids[1],
                        "layer_group": "insulation",
                        "layer_order": 2,
                        "layer_note": "Утеплення",
                    },
                ],
            },
        )
        assert patch_st == 200, f"Subject patch failed: {patch_data}"
        assert isinstance(patch_data, dict)
        patched = patch_data["subject"]
        assert patched["title"] == "QA Персонаж Оновлений"
        assert patched["hotspot_x"] == 61.0
        assert patched["zoom_scale"] == 1.65
        assert [it["layer_group"] for it in patched["items"]] == [
            "base",
            "insulation",
        ]

        # 4. Merchandiser видаляє персонажа через DELETE (каскадне прибирання шарів)
        del_st, _, del_data = asgi_request(
            "DELETE",
            f"/api/v1/studio/lookbooks/subjects/{draft_sub_id}",
            headers=merch_headers,
        )
        assert del_st == 200, f"Subject delete failed: {del_data}"
        assert isinstance(del_data, dict)
        assert del_data["deleted_subject_id"] == draft_sub_id

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM lookbook_subject_items
                WHERE subject_id = %s
                """,
                (draft_sub_id,),
            )
            assert int(cur.fetchone()["cnt"]) == 0

            cur.execute(
                """
                SELECT action FROM audit_logs
                WHERE entity_type = 'lookbook_subject' AND entity_id = %s
                ORDER BY id
                """,
                (draft_sub_id,),
            )
            actions = [r["action"] for r in cur.fetchall()]
            assert actions == [
                "lookbook_subject.create",
                "lookbook_subject.update",
                "lookbook_subject.delete",
            ]

        # 5. Admin може додати і прибрати персонажа на опублікованому Lookbook
        adm_st, _, adm_data = asgi_request(
            "POST",
            f"/api/v1/studio/lookbooks/{live_lb_id}/subjects",
            headers=admin_headers,
            body={
                "code": f"QA-ADM-{suffix}",
                "title": "QA Live Subject",
                "portrait_image_url": PORTRAIT_02,
                "hotspot_x": "25.00",
                "hotspot_y": "35.00",
                "zoom_scale": "1.30",
                "items": [
                    {
                        "product_id": pub_ids[0],
                        "layer_group": "footwear",
                        "layer_order": 1,
                        "layer_note": "Тестовий шар",
                    }
                ],
            },
        )
        assert adm_st == 201, f"Admin live subject create failed: {adm_data}"
        assert isinstance(adm_data, dict)
        live_sub_id = int(adm_data["subject"]["id"])
        created_subject_ids.append(live_sub_id)

        adm_del_st, _, _ = asgi_request(
            "DELETE",
            f"/api/v1/studio/lookbooks/subjects/{live_sub_id}",
            headers=admin_headers,
        )
        assert adm_del_st == 200

        # 6. Неіснуючий Lookbook / Subject повертає 404
        assert (
            asgi_request(
                "POST",
                "/api/v1/studio/lookbooks/999999999/subjects",
                headers=admin_headers,
                body={
                    "code": "QA-404",
                    "title": "Відсутній Lookbook",
                    "portrait_image_url": PORTRAIT_01,
                    "hotspot_x": "50.00",
                    "hotspot_y": "50.00",
                },
            )[0]
            == 404
        )
        assert (
            asgi_request(
                "PATCH",
                "/api/v1/studio/lookbooks/subjects/999999999",
                headers=admin_headers,
                body={"title": "Відсутній"},
            )[0]
            == 404
        )
        assert (
            asgi_request(
                "DELETE",
                "/api/v1/studio/lookbooks/subjects/999999999",
                headers=admin_headers,
            )[0]
            == 404
        )

        # 7. Defense in Depth: PostgreSQL CHECK-обмеження блокують невалідні дані
        with get_connection() as conn, conn.cursor() as cur:
            with (
                pytest.raises(psycopg.errors.CheckViolation),
                conn.transaction(),
            ):
                cur.execute(
                    """
                    INSERT INTO lookbook_subjects (
                        lookbook_id, code, title, portrait_image_url,
                        hotspot_x, hotspot_y, zoom_scale
                    )
                    VALUES (
                        %s, 'BAD-HX', 'Bad', '/static/a.webp', 150.00, 50.00, 1.25
                    )
                    """,
                    (live_lb_id,),
                )

            cur.execute(
                "SELECT id FROM lookbook_subjects WHERE lookbook_id = %s LIMIT 1",
                (live_lb_id,),
            )
            existing_sub_id = int(cur.fetchone()["id"])
            with (
                pytest.raises(psycopg.errors.CheckViolation),
                conn.transaction(),
            ):
                cur.execute(
                    """
                    INSERT INTO lookbook_subject_items (
                        subject_id, product_id, layer_group, layer_order
                    )
                    VALUES (%s, %s, 'invalid_group', 99)
                    """,
                    (existing_sub_id, pub_ids[0]),
                )
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            if created_subject_ids:
                cur.execute(
                    """
                    DELETE FROM audit_logs
                    WHERE entity_type = 'lookbook_subject'
                      AND entity_id = ANY(%s)
                    """,
                    (created_subject_ids,),
                )
                cur.execute(
                    "DELETE FROM lookbook_subjects WHERE id = ANY(%s)",
                    (created_subject_ids,),
                )
            if draft_lb_id is not None:
                cur.execute("DELETE FROM lookbooks WHERE id = %s", (draft_lb_id,))
            if draft_col_id is not None:
                cur.execute(
                    """
                    DELETE FROM audit_logs
                    WHERE entity_type = 'collection' AND entity_id = %s
                    """,
                    (draft_col_id,),
                )
                cur.execute("DELETE FROM collections WHERE id = %s", (draft_col_id,))
        _cleanup_tokens(user_ids)
