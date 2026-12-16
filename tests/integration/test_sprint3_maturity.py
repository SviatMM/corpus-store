"""Інтеграційні тести Sprint 3: WebP, аудит, X-Request-ID, OpenAPI, Alembic."""

import base64
import importlib.util
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from api import app
from conftest import asgi_request
from db.connection import get_connection
from repositories import (
    order_checkout_repo,
    order_common,
    order_payment_repo,
    order_queries_repo,
    order_repo,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = REPO_ROOT / "src" / "static"
IMAGES_DIR = STATIC_DIR / "assets" / "images"
JS_DIR = STATIC_DIR / "js"


def _login(email: str, password: str) -> dict[str, Any]:
    """Виконати реальний вхід через POST /api/v1/auth/login і повернути JSON-сесію."""
    status, _, data = asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Не вдалося увійти під {email}: {data}"
    assert isinstance(data, dict)
    return data


def _cleanup_refresh_tokens(user_ids: list[int]) -> None:
    """Прибрати тестові refresh-токени користувачів після завершення тесту."""
    if not user_ids:
        return
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM refresh_tokens WHERE user_id = ANY(%s)", (user_ids,))


def _get_location_id(code: str) -> int:
    """Отримати ID активної локації за кодом (наприклад ST-LVIV або ST-KYIV)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM locations WHERE code = %s", (code,))
        row = cur.fetchone()
        assert row is not None, f"Локацію {code} не знайдено"
        return int(row["id"])


def _get_published_variant_with_stock(location_id: int) -> dict[str, Any]:
    """Знайти опублікований активний SKU з вільним залишком на вказаній локації."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT pv.id AS variant_id, pv.sku, pv.price,
                   i.stock_qty, i.reserved_qty
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            JOIN inventory i ON i.variant_id = pv.id AND i.location_id = %s
            WHERE p.status = 'published'
              AND p.is_active = TRUE
              AND pv.is_active = TRUE
              AND (i.stock_qty - i.reserved_qty) >= 2
            ORDER BY pv.id
            LIMIT 1
            """,
            (location_id,),
        )
        row = cur.fetchone()
        assert row is not None, f"Не знайдено SKU з залишком на локації {location_id}"
        return dict(row)


def test_webp_assets_zero_png_in_db_and_frontend_hardening() -> None:
    """Перевірити WebP на диску, 0 .png у БД, lazy-loading і відсутність localhost."""
    # 1. На диску в static/assets/images/ усі 31 асет у .webp і жодного .png
    top_pngs = list(IMAGES_DIR.glob("*.png"))
    top_webps = list(IMAGES_DIR.glob("*.webp"))
    assert top_pngs == [], f"Залишилися старі PNG-файли: {top_pngs}"
    assert len(top_webps) >= 31

    # 1.1 Статика віддає .webp із точним Content-Type: image/webp (сумісно з nosniff)
    img_status, img_headers, _ = asgi_request(
        "GET", f"/static/assets/images/{top_webps[0].name}"
    )
    assert img_status == 200
    assert img_headers.get("content-type") == "image/webp"

    # 2. У store_db немає вбудованих шляхів /static/assets/images/*.png
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM product_images
            WHERE url LIKE '/static/assets/images/%.png'
            """
        )
        assert int(cur.fetchone()["cnt"]) == 0

        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM collections
            WHERE cover_image_url LIKE '/static/assets/images/%.png'
            """
        )
        assert int(cur.fetchone()["cnt"]) == 0

        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM lookbooks
            WHERE image_url LIKE '/static/assets/images/%.png'
            """
        )
        assert int(cur.fetchone()["cnt"]) == 0

    # 3. У JS-файлах немає .png-посилань, хардкод-localhost :8101/:8102 і є lazy+async
    for js_file in JS_DIR.glob("*.js"):
        content = js_file.read_text(encoding="utf-8")
        assert "/static/assets/images/" not in content or ".png" not in content, (
            f"Знайдено .png посилання у {js_file.name}"
        )
        assert "http://127.0.0.1:8101" not in content, (
            f"Знайдено хардкод :8101 у {js_file.name}"
        )
        assert "http://127.0.0.1:8102" not in content, (
            f"Знайдено хардкод :8102 у {js_file.name}"
        )
        assert ".innerHTML" not in content, f"Заборонений .innerHTML у {js_file.name}"

    catalog_js = (JS_DIR / "catalog.js").read_text(encoding="utf-8")
    lookbook_js = (JS_DIR / "lookbook.js").read_text(encoding="utf-8")
    assert 'loading: "lazy"' in catalog_js
    assert 'decoding: "async"' in catalog_js
    assert 'loading: "lazy"' in lookbook_js
    assert 'decoding: "async"' in lookbook_js

    # 3b. Усі відносні ES-імпорти у JS мають той самий ?v=-токен, що й index.html
    index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    app_tag_match = re.search(
        r'src="/static/js/app\.js(\?v=[A-Za-z0-9_-]+)?"', index_html
    )
    assert app_tag_match is not None, "У index.html не знайдено app.js"
    expected_suffix = app_tag_match.group(1) or ""
    for js_file in JS_DIR.glob("*.js"):
        content = js_file.read_text(encoding="utf-8")
        for imp_match in re.finditer(
            r'from\s+"(\./[a-z0-9_-]+\.js(?:\?v=[A-Za-z0-9_-]+)?)"', content
        ):
            spec = imp_match.group(1)
            assert spec.endswith(f".js{expected_suffix}"), (
                f"Розсинхрон кеш-версії ES-модуля у {js_file.name}: "
                f"{spec} (очікувався суфікс {expected_suffix!r})"
            )

    # 4. Публічний конфіг /api/v1/config повертає URL-адреси BANK/CRM/STORE
    cfg_status, _, cfg_data = asgi_request("GET", "/api/v1/config")
    assert cfg_status == 200
    assert isinstance(cfg_data, dict)
    assert cfg_data["bank_public_url"].startswith("http")
    assert cfg_data["crm_public_url"].startswith("http")
    assert cfg_data["store_public_url"].startswith("http")


def test_studio_webp_upload_accepted_with_magic_bytes() -> None:
    """Перевірити, що Студія каталогу приймає валідний WebP (RIFF...WEBP) у base64."""
    # 1. Авторизуємося як мерчендайзер і готуємо мінімальний валідний WebP (>= 100 Б)
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    merch_headers = {"Authorization": f"Bearer {merch['access_token']}"}
    webp_bytes = b"RIFF" + b"\x70\x00\x00\x00" + b"WEBP" + (b"VP8 " + b"\x00" * 108)
    b64_payload = base64.b64encode(webp_bytes).decode("ascii")
    uploaded_path: Path | None = None

    try:
        # 2. Завантажуємо .webp через POST /api/v1/studio/media/upload
        status, _, data = asgi_request(
            "POST",
            "/api/v1/studio/media/upload",
            headers=merch_headers,
            body={
                "filename": "qa-sprint3.webp",
                "content_type": "image/webp",
                "data_base64": b64_payload,
            },
        )
        assert status == 201, f"WebP upload failed: {data}"
        assert isinstance(data, dict)
        url = str(data["url"])
        assert url.startswith("/static/assets/images/uploads/")
        assert url.endswith(".webp")
        assert data["size_bytes"] == len(webp_bytes)

        uploaded_path = REPO_ROOT / "src" / url.lstrip("/")
        assert uploaded_path.exists()
    finally:
        if uploaded_path and uploaded_path.exists():
            uploaded_path.unlink()
        _cleanup_refresh_tokens([int(merch["user"]["id"])])


def test_x_request_id_propagation_echo_and_sanitization() -> None:
    """Перевірити генерацію, echo безпечного та відхилення брудного X-Request-ID."""
    # 1. Без заголовка генерується безпечний 16-символьний hex X-Request-ID
    st1, hdr1, _ = asgi_request("GET", "/api/v1/health")
    assert st1 == 200
    generated_id = hdr1.get("x-request-id", "")
    assert re.fullmatch(r"[0-9a-f]{16}", generated_id)

    # 2. Безпечний вхідний X-Request-ID повертається без змін у відповіді
    custom_id = f"trace-s3.{uuid.uuid4().hex[:10]}"
    st2, hdr2, _ = asgi_request(
        "GET",
        "/api/v1/config",
        headers={"X-Request-ID": custom_id},
    )
    assert st2 == 200
    assert hdr2.get("x-request-id") == custom_id

    # 3. Небезпечний X-Request-ID (пробіли/скрипт/довгий) замінюється новим hex ID
    unsafe_id = "bad id <script>alert(1)</script>"
    st3, hdr3, _ = asgi_request(
        "GET",
        "/api/v1/health",
        headers={"X-Request-ID": unsafe_id},
    )
    assert st3 == 200
    sanitized_id = hdr3.get("x-request-id", "")
    assert sanitized_id != unsafe_id
    assert re.fullmatch(r"[0-9a-f]{16}", sanitized_id)


def test_order_status_history_transitions_and_manager_scope() -> None:
    """Перевірити історію переходів статусів замовлення та RBAC-область менеджера."""
    # 1. Авторизуємо адміна, львівського менеджера, київського менеджера й клієнта
    admin = _login("admin@corpusterrae.ua", "admin2026")
    lviv_mgr = _login("lviv.manager@corpusterrae.ua", "manager2026")
    kyiv_mgr = _login("kyiv.manager@corpusterrae.ua", "manager2026")
    client = _login("client@corpusterrae.ua", "corpus2026")

    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    lviv_headers = {"Authorization": f"Bearer {lviv_mgr['access_token']}"}
    kyiv_headers = {"Authorization": f"Bearer {kyiv_mgr['access_token']}"}
    client_headers = {"Authorization": f"Bearer {client['access_token']}"}

    lviv_loc_id = _get_location_id("ST-LVIV")
    sku = _get_published_variant_with_stock(lviv_loc_id)
    created_order_id: int | None = None
    orig_stock = int(sku["stock_qty"])
    orig_reserved = int(sku["reserved_qty"])
    trace_id = f"req-osh-{uuid.uuid4().hex[:8]}"

    try:
        # 2. Львівський менеджер створює POS-замовлення (cod -> packing), потім shipped
        pos_st, _, pos_data = asgi_request(
            "POST",
            "/api/v1/admin/orders",
            headers={**lviv_headers, "X-Request-ID": trace_id},
            body={
                "customer_id": int(client["user"]["id"]),
                "channel": "pos",
                "fulfillment_type": "pickup",
                "location_id": lviv_loc_id,
                "payment_method": "cod",
                "items": [{"variant_id": int(sku["variant_id"]), "quantity": 1}],
                "manager_note": "Sprint 3 history test",
            },
        )
        assert pos_st == 201, f"POS create failed: {pos_data}"
        assert isinstance(pos_data, dict)
        created_order_id = int(pos_data["order"]["id"])

        ship_st, _, ship_data = asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{created_order_id}/status",
            headers={**lviv_headers, "X-Request-ID": trace_id},
            body={"status": "shipped"},
        )
        assert ship_st == 200, f"Status update failed: {ship_data}"

        # 3. Львівський менеджер і адмін бачать повну історію (None->packing->shipped)
        hist_st, _, hist_data = asgi_request(
            "GET",
            f"/api/v1/admin/orders/{created_order_id}/history",
            headers=lviv_headers,
        )
        assert hist_st == 200, f"History read failed: {hist_data}"
        assert isinstance(hist_data, dict)
        assert hist_data["order_id"] == created_order_id
        transitions = [(h["from_status"], h["to_status"]) for h in hist_data["history"]]
        assert transitions == [(None, "packing"), ("packing", "shipped")]

        adm_hist_st, _, _ = asgi_request(
            "GET",
            f"/api/v1/admin/orders/{created_order_id}/history",
            headers=admin_headers,
        )
        assert adm_hist_st == 200

        # 4. Київський менеджер (інший простір) та клієнт отримують 403, гість — 401
        kyiv_st, _, _ = asgi_request(
            "GET",
            f"/api/v1/admin/orders/{created_order_id}/history",
            headers=kyiv_headers,
        )
        assert kyiv_st == 403

        cli_st, _, _ = asgi_request(
            "GET",
            f"/api/v1/admin/orders/{created_order_id}/history",
            headers=client_headers,
        )
        assert cli_st == 403

        anon_st, _, _ = asgi_request(
            "GET",
            f"/api/v1/admin/orders/{created_order_id}/history",
        )
        assert anon_st == 401

        missing_st, _, _ = asgi_request(
            "GET",
            "/api/v1/admin/orders/999999999/history",
            headers=admin_headers,
        )
        assert missing_st == 404
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            if created_order_id is not None:
                cur.execute(
                    "DELETE FROM audit_logs WHERE entity_type = 'order' "
                    "AND entity_id = %s",
                    (created_order_id,),
                )
                cur.execute(
                    "DELETE FROM outbox_events WHERE aggregate_id = %s",
                    (created_order_id,),
                )
                cur.execute("DELETE FROM orders WHERE id = %s", (created_order_id,))
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = %s, reserved_qty = %s
                WHERE location_id = %s AND variant_id = %s
                """,
                (orig_stock, orig_reserved, lviv_loc_id, int(sku["variant_id"])),
            )
        _cleanup_refresh_tokens(
            [
                int(admin["user"]["id"]),
                int(lviv_mgr["user"]["id"]),
                int(kyiv_mgr["user"]["id"]),
                int(client["user"]["id"]),
            ]
        )


def test_audit_logs_recording_filtering_and_admin_only_rbac() -> None:
    """Перевірити запис audit_logs (promo + request_id), фільтри та AdminOnly 403."""
    # 1. Авторизуємося під усіма ролями для перевірки RBAC на /admin/audit-logs
    admin = _login("admin@corpusterrae.ua", "admin2026")
    manager = _login("lviv.manager@corpusterrae.ua", "manager2026")
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    client = _login("client@corpusterrae.ua", "corpus2026")

    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    promo_code = f"S3AUD{uuid.uuid4().hex[:6].upper()}"
    trace_id = f"req-audit-{uuid.uuid4().hex[:8]}"
    created_promo_id: int | None = None

    try:
        # 2. Неадміни отримують 403, анонім — 401 на GET /api/v1/admin/audit-logs
        assert asgi_request("GET", "/api/v1/admin/audit-logs")[0] == 401
        for non_admin in (manager, merch, client):
            st, _, _ = asgi_request(
                "GET",
                "/api/v1/admin/audit-logs",
                headers={"Authorization": f"Bearer {non_admin['access_token']}"},
            )
            assert st == 403

        # 3. Адмін створює та оновлює промокод із власним X-Request-ID
        cr_st, _, cr_data = asgi_request(
            "POST",
            "/api/v1/admin/promos",
            headers={**admin_headers, "X-Request-ID": trace_id},
            body={
                "code": promo_code,
                "discount_type": "fixed",
                "discount_value": "250.00",
                "min_order_total": "1500.00",
                "valid_until": "2030-01-01T00:00:00Z",
                "is_active": True,
                "max_uses": 10,
                "per_user_limit": 2,
            },
        )
        assert cr_st == 201, f"Promo create failed: {cr_data}"
        assert isinstance(cr_data, dict)
        created_promo_id = int(cr_data["promo"]["id"])

        up_st, _, _ = asgi_request(
            "PATCH",
            f"/api/v1/admin/promos/{created_promo_id}",
            headers={**admin_headers, "X-Request-ID": trace_id},
            body={"is_active": False},
        )
        assert up_st == 200

        # 4. Перевіряємо фільтри entity_type/action, пагінацію та request_id в аудиті
        log_st, _, log_data = asgi_request(
            "GET",
            "/api/v1/admin/audit-logs?entity_type=promo_code&limit=10&offset=0",
            headers=admin_headers,
        )
        assert log_st == 200
        assert isinstance(log_data, dict)
        assert log_data["limit"] == 10
        assert log_data["offset"] == 0
        assert log_data["total"] >= 2

        matching = [
            entry
            for entry in log_data["logs"]
            if entry["entity_id"] == created_promo_id
        ]
        actions = {entry["action"] for entry in matching}
        assert {"promo.create", "promo.update"}.issubset(actions)
        for entry in matching:
            assert entry["request_id"] == trace_id
            assert entry["actor_user_id"] == int(admin["user"]["id"])

        # Фільтр за конкретною дією promo.update
        upd_st, _, upd_data = asgi_request(
            "GET",
            "/api/v1/admin/audit-logs?entity_type=promo_code&action=promo.update&limit=5",
            headers=admin_headers,
        )
        assert upd_st == 200
        assert isinstance(upd_data, dict)
        assert any(e["entity_id"] == created_promo_id for e in upd_data["logs"])
        assert all(e["action"] == "promo.update" for e in upd_data["logs"])
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            if created_promo_id is not None:
                cur.execute(
                    "DELETE FROM audit_logs WHERE entity_type = 'promo_code' "
                    "AND entity_id = %s",
                    (created_promo_id,),
                )
                cur.execute(
                    "DELETE FROM promo_codes WHERE id = %s", (created_promo_id,)
                )
        _cleanup_refresh_tokens(
            [
                int(admin["user"]["id"]),
                int(manager["user"]["id"]),
                int(merch["user"]["id"]),
                int(client["user"]["id"]),
            ]
        )


def test_audit_logs_record_studio_variant_and_supply_transfer() -> None:
    """Перевірити аудит мутацій Студії (variant.update) та складу (supply.transfer)."""
    # 1. Авторизуємося адміністратором і вибираємо SKU та локації для тесту
    admin = _login("admin@corpusterrae.ua", "admin2026")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    wh_id = _get_location_id("WH-KYIV-HUB")
    lviv_id = _get_location_id("ST-LVIV")
    sku = _get_published_variant_with_stock(wh_id)
    variant_id = int(sku["variant_id"])
    orig_price = sku["price"]
    trace_id = f"req-stsup-{uuid.uuid4().hex[:8]}"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT stock_qty FROM inventory
            WHERE location_id = %s AND variant_id = %s
            """,
            (wh_id, variant_id),
        )
        orig_wh_stock = int(cur.fetchone()["stock_qty"])
        cur.execute(
            """
            SELECT stock_qty FROM inventory
            WHERE location_id = %s AND variant_id = %s
            """,
            (lviv_id, variant_id),
        )
        lviv_row = cur.fetchone()
        orig_lviv_stock = int(lviv_row["stock_qty"]) if lviv_row else 0

    transfer_id: int | None = None
    try:
        # 2. Адмін оновлює ціну SKU у Студії та робить переміщення Склад -> Львів
        var_st, _, _ = asgi_request(
            "PATCH",
            f"/api/v1/studio/variants/{variant_id}",
            headers={**admin_headers, "X-Request-ID": trace_id},
            body={"price": str(orig_price)},
        )
        assert var_st == 200

        tr_st, _, tr_data = asgi_request(
            "POST",
            "/api/v1/supply/transfers",
            headers={**admin_headers, "X-Request-ID": trace_id},
            body={
                "to_location_id": lviv_id,
                "variant_id": variant_id,
                "quantity": 1,
            },
        )
        assert tr_st == 201, f"Transfer failed: {tr_data}"
        assert isinstance(tr_data, dict)
        transfer_id = int(tr_data["transfer"]["transfer_id"])

        # 3. Перевіряємо наявність обох записів у GET /api/v1/admin/audit-logs
        var_logs_st, _, var_logs = asgi_request(
            "GET",
            "/api/v1/admin/audit-logs?entity_type=product_variant&action=variant.update&limit=10",
            headers=admin_headers,
        )
        assert var_logs_st == 200
        assert isinstance(var_logs, dict)
        assert any(
            row["entity_id"] == variant_id and row["request_id"] == trace_id
            for row in var_logs["logs"]
        )

        tr_logs_st, _, tr_logs = asgi_request(
            "GET",
            "/api/v1/admin/audit-logs?entity_type=stock_transfer&action=supply.transfer&limit=10",
            headers=admin_headers,
        )
        assert tr_logs_st == 200
        assert isinstance(tr_logs, dict)
        assert any(
            row["entity_id"] == transfer_id and row["request_id"] == trace_id
            for row in tr_logs["logs"]
        )
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM audit_logs WHERE request_id = %s",
                (trace_id,),
            )
            if transfer_id is not None:
                cur.execute(
                    "DELETE FROM outbox_events WHERE aggregate_type = 'stock_transfer' "
                    "AND aggregate_id = %s",
                    (transfer_id,),
                )
                cur.execute(
                    "DELETE FROM stock_transfers WHERE id = %s",
                    (transfer_id,),
                )
            cur.execute(
                """
                UPDATE inventory SET stock_qty = %s
                WHERE location_id = %s AND variant_id = %s
                """,
                (orig_wh_stock, wh_id, variant_id),
            )
            cur.execute(
                """
                UPDATE inventory SET stock_qty = %s
                WHERE location_id = %s AND variant_id = %s
                """,
                (orig_lviv_stock, lviv_id, variant_id),
            )
        _cleanup_refresh_tokens([int(admin["user"]["id"])])


def test_openapi_has_typed_response_models_for_core_routes() -> None:
    """Перевірити наявність типізованих $ref response_model в OpenAPI-схемі."""
    schema = app.openapi()
    paths = schema["paths"]

    expected_routes = [
        ("/api/v1/health", "get", "200", "HealthResponse"),
        ("/api/v1/config", "get", "200", "PublicConfigResponse"),
        ("/api/v1/auth/login", "post", "200", "AuthSessionResponse"),
        ("/api/v1/auth/me", "get", "200", "ProfileResponse"),
        ("/api/v1/orders", "post", "201", "CheckoutOrderResponse"),
        ("/api/v1/orders", "get", "200", "OrderListResponse"),
        ("/api/v1/cart", "get", "200", "CartSnapshotResponse"),
        ("/api/v1/cart/validate-promo", "post", "200", "PromoValidateResponse"),
        ("/api/v1/wishlist", "get", "200", "WishlistResponse"),
        ("/api/v1/admin/orders", "get", "200", "AdminOrderListResponse"),
        (
            "/api/v1/admin/orders/{order_id}/history",
            "get",
            "200",
            "OrderStatusHistoryResponse",
        ),
        ("/api/v1/admin/audit-logs", "get", "200", "AuditLogsResponse"),
        ("/api/v1/admin/promos", "get", "200", "PromoListResponse"),
        ("/api/v1/webhooks/corpus-bank", "post", "200", "BankWebhookResponse"),
        ("/api/v1/webhooks/corpus-crm", "post", "200", "CrmWebhookResponse"),
    ]
    for path, method, status_code, model_name in expected_routes:
        resp_obj = paths[path][method]["responses"][status_code]
        json_schema = resp_obj["content"]["application/json"]["schema"]
        assert json_schema.get("$ref") == f"#/components/schemas/{model_name}", (
            f"Очікувався $ref {model_name} для {method.upper()} {path}, "
            f"отримано: {json_schema}"
        )


def test_order_repo_facade_parity_and_size() -> None:
    """Перевірити, що order_repo.py є тонким фасадом із 100% паритетом символів."""
    facade_path = REPO_ROOT / "src" / "repositories" / "order_repo.py"
    facade_lines = facade_path.read_text(encoding="utf-8").splitlines()
    assert len(facade_lines) <= 80

    submodules = (
        order_common,
        order_checkout_repo,
        order_payment_repo,
        order_queries_repo,
    )
    assert len(order_repo.__all__) == 20
    for symbol in order_repo.__all__:
        facade_attr = getattr(order_repo, symbol)
        assert callable(facade_attr)
        matches = [getattr(mod, symbol) for mod in submodules if hasattr(mod, symbol)]
        assert any(m is facade_attr for m in matches), (
            f"Символ {symbol} у order_repo не збігається з декомпозованим модулем"
        )


def test_alembic_baseline_config_and_db_stamp() -> None:
    """Перевірити Alembic-ланцюжок 0001 -> 0006_lookbook_visual_parity."""
    # 1. Перевіряємо наявність alembic.ini, alembic/env.py та ревізій 0001..0006
    assert (REPO_ROOT / "alembic.ini").is_file()
    env_path = REPO_ROOT / "alembic" / "env.py"
    rev_path = REPO_ROOT / "alembic" / "versions" / "0001_baseline_schema.py"
    rev2_path = REPO_ROOT / "alembic" / "versions" / "0002_lookbook_subjects.py"
    rev3_path = REPO_ROOT / "alembic" / "versions" / "0003_creative_dam_models.py"
    rev4_path = REPO_ROOT / "alembic" / "versions" / "0004_consolidate_lot001_sutura.py"
    rev5_path = REPO_ROOT / "alembic" / "versions" / "0005_product_media_integrity.py"
    rev6_path = REPO_ROOT / "alembic" / "versions" / "0006_lookbook_visual_parity.py"
    assert env_path.is_file()
    assert rev_path.is_file()
    assert rev2_path.is_file()
    assert rev3_path.is_file()
    assert rev4_path.is_file()
    assert rev5_path.is_file()
    assert rev6_path.is_file()

    # 2. Перевіряємо ревізії й захист від руйнівного downgrade() у міграціях
    rev_spec = importlib.util.spec_from_file_location("baseline_rev", rev_path)
    assert rev_spec is not None
    assert rev_spec.loader is not None
    rev_mod = importlib.util.module_from_spec(rev_spec)
    rev_spec.loader.exec_module(rev_mod)
    assert rev_mod.revision == "0001_baseline"
    assert rev_mod.down_revision is None
    with pytest.raises(NotImplementedError):
        rev_mod.downgrade()

    rev2_spec = importlib.util.spec_from_file_location("lookbook_sub_rev", rev2_path)
    assert rev2_spec is not None
    assert rev2_spec.loader is not None
    rev2_mod = importlib.util.module_from_spec(rev2_spec)
    rev2_spec.loader.exec_module(rev2_mod)
    assert rev2_mod.revision == "0002_lookbook_subjects"
    assert rev2_mod.down_revision == "0001_baseline"

    rev3_spec = importlib.util.spec_from_file_location("creative_dam_rev", rev3_path)
    assert rev3_spec is not None
    assert rev3_spec.loader is not None
    rev3_mod = importlib.util.module_from_spec(rev3_spec)
    rev3_spec.loader.exec_module(rev3_mod)
    assert rev3_mod.revision == "0003_creative_dam_models"
    assert rev3_mod.down_revision == "0002_lookbook_subjects"

    rev4_spec = importlib.util.spec_from_file_location("lot001_rev", rev4_path)
    assert rev4_spec is not None
    assert rev4_spec.loader is not None
    rev4_mod = importlib.util.module_from_spec(rev4_spec)
    rev4_spec.loader.exec_module(rev4_mod)
    assert rev4_mod.revision == "0004_consolidate_lot001_sutura"
    assert rev4_mod.down_revision == "0003_creative_dam_models"

    rev5_spec = importlib.util.spec_from_file_location("media_integrity_rev", rev5_path)
    assert rev5_spec is not None
    assert rev5_spec.loader is not None
    rev5_mod = importlib.util.module_from_spec(rev5_spec)
    rev5_spec.loader.exec_module(rev5_mod)
    assert rev5_mod.revision == "0005_product_media_integrity"
    assert rev5_mod.down_revision == "0004_consolidate_lot001_sutura"
    with pytest.raises(NotImplementedError):
        rev5_mod.downgrade()

    rev6_spec = importlib.util.spec_from_file_location("lookbook_parity_rev", rev6_path)
    assert rev6_spec is not None
    assert rev6_spec.loader is not None
    rev6_mod = importlib.util.module_from_spec(rev6_spec)
    rev6_spec.loader.exec_module(rev6_mod)
    assert rev6_mod.revision == "0006_lookbook_visual_parity"
    assert rev6_mod.down_revision == "0005_product_media_integrity"
    with pytest.raises(NotImplementedError):
        rev6_mod.downgrade()

    # 3. Перевіряємо, що поточна store_db оновлена до 0006_lookbook_visual_parity
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        versions = [row["version_num"] for row in cur.fetchall()]
    assert versions == ["0006_lookbook_visual_parity"]

    # 4. Перевіряємо CLI `python -m alembic current` без shell=True
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"alembic current failed: {proc.stderr}"
    assert "0006_lookbook_visual_parity (head)" in proc.stdout
