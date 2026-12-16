"""Інтеграційні тести RBAC, Auth 2.0, POS-замовлень, резервів і заголовків API."""

import base64
import struct
import uuid
import zlib
from pathlib import Path

from conftest import asgi_request as _asgi_request
from db.connection import get_connection


def _login(email: str, password: str) -> dict:
    """Увійти під тестовим користувачем і повернути токени разом із профілем."""
    status, _, data = _asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Login failed for {email}: {status} {data}"
    return data


def _cleanup_tokens(user_ids: list[int], keep_since_minutes: int = 5) -> None:
    """Видалити тестові refresh-токени, створені за останні хвилини."""
    if not user_ids:
        return
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM refresh_tokens
            WHERE user_id = ANY(%s)
              AND created_at > now() - make_interval(mins => %s)
            """,
            (user_ids, keep_since_minutes),
        )


def test_health_endpoint_and_security_headers():
    """Перевірити /api/v1/health (200 + DB connected) і базові security headers."""
    status, headers, data = _asgi_request("GET", "/api/v1/health")

    assert status == 200
    assert data == {"status": "ok", "db": "connected"}
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert headers.get("referrer-policy") == "strict-origin-when-cross-origin"


def test_rbac_blocks_anonymous_and_customer_on_staff_admin_endpoints():
    """Неавторизовані отримують 401, а customer — 403 на всіх ops/admin маршрутах."""
    client_auth = _login("client@corpusterrae.ua", "corpus2026")
    client_headers = {"Authorization": f"Bearer {client_auth['access_token']}"}
    protected_endpoints = [
        ("GET", "/api/v1/supply", None),
        ("GET", "/api/v1/db/stats", None),
        ("POST", "/api/v1/demo/restock", None),
        ("GET", "/api/v1/admin/orders", None),
        ("GET", "/api/v1/admin/customers?q=client", None),
        ("GET", "/api/v1/admin/users", None),
    ]
    try:
        for method, path, body in protected_endpoints:
            # 1. Без Bearer-токена завжди повертається 401 Unauthorized
            anon_status, _, _ = _asgi_request(method, path, body=body)
            assert anon_status == 401, f"Expected 401 on {method} {path}"

            # 2. З токеном звичайного покупця повертається 403 Forbidden
            cust_status, _, _ = _asgi_request(
                method, path, body=body, headers=client_headers
            )
            assert cust_status == 403, f"Expected 403 for customer on {method} {path}"
    finally:
        _cleanup_tokens([client_auth["user"]["id"]])


def test_auth_refresh_rotation_and_reuse_rejection():
    """Ротація Refresh-токена видає нову пару й блокує повторне використання старого."""
    login_data = _login("client@corpusterrae.ua", "corpus2026")
    user_id = login_data["user"]["id"]
    old_refresh = login_data["refresh_token"]
    try:
        # 1. Перевіряємо повний контракт user та GET /api/v1/auth/me
        assert "last_name" in login_data["user"]
        assert "customer_tier" in login_data["user"]
        assert "location_code" in login_data["user"]

        me_status, _, me_data = _asgi_request(
            "GET",
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {login_data['access_token']}"},
        )
        assert me_status == 200
        assert me_data["user"]["id"] == user_id
        assert isinstance(me_data["addresses"], list)

        # 2. Проводимо ротацію refresh-токена — отримуємо новий access і refresh
        ref_status, _, ref_data = _asgi_request(
            "POST",
            "/api/v1/auth/refresh",
            body={"refresh_token": old_refresh},
        )
        assert ref_status == 200
        assert ref_data["refresh_token"] != old_refresh
        assert ref_data["access_token"]
        assert ref_data["user"]["id"] == user_id

        # 3. Повторне використання вже ротованого старого токена повертає 401
        reuse_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/refresh",
            body={"refresh_token": old_refresh},
        )
        assert reuse_status == 401
    finally:
        _cleanup_tokens([user_id])


def test_manager_store_scope_pos_order_and_admin_access():
    """Менеджер Львова працює зі ST-LVIV, отримує 403 на ST-KYIV; адмін бачить усе."""
    lviv_auth = _login("lviv.manager@corpusterrae.ua", "manager2026")
    admin_auth = _login("admin@corpusterrae.ua", "admin2026")
    lviv_headers = {"Authorization": f"Bearer {lviv_auth['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    created_order_ids: list[int] = []
    created_guest_emails: list[str] = []

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, code FROM locations WHERE code IN ('ST-KYIV', 'ST-LVIV')"
        )
        loc_by_code = {r["code"]: r["id"] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT inv.variant_id
            FROM inventory inv
            JOIN product_variants pv ON pv.id = inv.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE inv.location_id = %s
              AND (inv.stock_qty - inv.reserved_qty) >= 2
              AND p.is_active = TRUE
            ORDER BY inv.variant_id
            LIMIT 1
            """,
            (loc_by_code["ST-LVIV"],),
        )
        test_variant_id = cur.fetchone()["variant_id"]

    kyiv_loc_id = loc_by_code["ST-KYIV"]
    lviv_loc_id = loc_by_code["ST-LVIV"]
    guest_email = f"pos.test.{uuid.uuid4().hex[:8]}@guest.corpusterrae.ua"
    created_guest_emails.append(guest_email)

    try:
        # 1. Менеджер Львова бачить замовлення лише зі свого простору ST-LVIV
        ord_status, _, ord_data = _asgi_request(
            "GET", "/api/v1/admin/orders", headers=lviv_headers
        )
        assert ord_status == 200
        assert ord_data["scope_location_id"] == lviv_loc_id

        # 2. Менеджер Львова отримує 403 на Київ (замовлення, POS і переміщення)
        kyiv_list_status, _, _ = _asgi_request(
            "GET",
            f"/api/v1/admin/orders?location_id={kyiv_loc_id}",
            headers=lviv_headers,
        )
        assert kyiv_list_status == 403

        kyiv_transfer_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/supply/transfers",
            headers=lviv_headers,
            body={
                "to_location_id": kyiv_loc_id,
                "variant_id": test_variant_id,
                "quantity": 1,
            },
        )
        assert kyiv_transfer_status == 403

        kyiv_pos_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/admin/orders",
            headers=lviv_headers,
            body={
                "customer_email": guest_email,
                "items": [{"variant_id": test_variant_id, "quantity": 1}],
                "fulfillment_type": "pickup",
                "location_id": kyiv_loc_id,
                "payment_method": "pos_terminal",
            },
        )
        assert kyiv_pos_status == 403

        # 3. Менеджер не має доступу до /db/stats і /admin/users (403)
        assert _asgi_request("GET", "/api/v1/db/stats", headers=lviv_headers)[0] == 403
        assert (
            _asgi_request("GET", "/api/v1/admin/users", headers=lviv_headers)[0] == 403
        )

        # 4. Менеджер Львова створює POS-замовлення у ST-LVIV (201 + paid + ПРРО)
        pos_status, _, pos_data = _asgi_request(
            "POST",
            "/api/v1/admin/orders",
            headers=lviv_headers,
            body={
                "customer_email": guest_email,
                "customer_last_name": "Тестовий",
                "customer_first_name": "Клієнт",
                "customer_phone": "+380671234567",
                "items": [{"variant_id": test_variant_id, "quantity": 1}],
                "fulfillment_type": "pickup",
                "payment_method": "pos_terminal",
                "manager_note": "Тест POS ST-LVIV",
                "channel": "pos",
            },
        )
        assert pos_status == 201, f"POS create failed: {pos_data}"
        pos_order = pos_data["order"]
        created_order_ids.append(pos_order["id"])
        assert pos_order["status"] == "paid"
        assert pos_order["channel"] == "pos"
        assert pos_order["fulfillment_location_id"] == lviv_loc_id
        assert len(pos_order["receipts"]) == 1
        assert pos_order["receipts"][0]["receipt_type"] == "sell"

        # 5. Скасування POS-замовлення повертає залишок і видає чек повернення
        cancel_status, _, cancel_data = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{pos_order['id']}/status",
            headers=lviv_headers,
            body={"status": "cancelled"},
        )
        assert cancel_status == 200
        assert cancel_data["order"]["status"] == "refunded"

        # 6. Адмін отримує 200 на /db/stats та /admin/users і не може понизити себе
        stats_status, _, stats_data = _asgi_request(
            "GET", "/api/v1/db/stats", headers=admin_headers
        )
        assert stats_status == 200
        assert stats_data["total_tables"] == 41
        assert "lookbook_subjects" in stats_data["tables"]
        assert "lookbook_subject_items" in stats_data["tables"]
        assert "webhook_processed_events" in stats_data["tables"]
        assert "brand_models" in stats_data["tables"]
        assert "media_assets" in stats_data["tables"]
        assert "media_templates" in stats_data["tables"]
        assert "model_looks" in stats_data["tables"]
        assert "media_production_briefs" in stats_data["tables"]

        users_status, _, users_data = _asgi_request(
            "GET", "/api/v1/admin/users", headers=admin_headers
        )
        assert users_status == 200
        assert len(users_data["users"]) >= 6

        self_demote_status, _, _ = _asgi_request(
            "PATCH",
            f"/api/v1/admin/users/{admin_auth['user']['id']}",
            headers=admin_headers,
            body={"role": "customer"},
        )
        assert self_demote_status == 400
    finally:
        _cleanup_tokens([lviv_auth["user"]["id"], admin_auth["user"]["id"]])
        with get_connection() as conn, conn.cursor() as cur:
            if created_order_ids:
                cur.execute(
                    """
                    DELETE FROM outbox_events
                    WHERE (aggregate_type = 'order' AND aggregate_id = ANY(%s))
                       OR (payload_json->>'order_id')::bigint = ANY(%s)
                    """,
                    (created_order_ids, created_order_ids),
                )
                cur.execute(
                    "DELETE FROM orders WHERE id = ANY(%s)", (created_order_ids,)
                )
            if created_guest_emails:
                cur.execute(
                    "DELETE FROM users WHERE email = ANY(%s)",
                    (created_guest_emails,),
                )


def test_register_lockout_addresses_and_reservation_expiry():
    """Перевірити реєстрацію 409, lockout 429, адреси + IDOR і прострочення резерву."""
    temp_email = f"temp.qa.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    temp_user_id: int | None = None
    created_order_ids: list[int] = []

    try:
        # 1. Реєструємо нового покупця з роздільним ПІБ і перевіряємо дублікат 409
        reg_status, _, reg_data = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={
                "email": temp_email,
                "password": "secret-pass-123",
                "last_name": "Петренко",
                "first_name": "Ірина",
                "middle_name": "Олегівна",
                "phone": "+380991112233",
            },
        )
        assert reg_status == 201
        temp_user_id = reg_data["user"]["id"]
        assert reg_data["user"]["last_name"] == "Петренко"
        assert reg_data["user"]["first_name"] == "Ірина"
        assert reg_data["user"]["middle_name"] == "Олегівна"

        dup_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={"email": temp_email, "password": "secret-pass-123"},
        )
        assert dup_status == 409

        user_headers = {"Authorization": f"Bearer {reg_data['access_token']}"}

        # 2. Додаємо товар через mode='add' і перевіряємо помилку без адреси доставки
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM product_variants ORDER BY id LIMIT 1")
            variant_id = cur.fetchone()["id"]

        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=user_headers,
                body={"variant_id": variant_id, "quantity": 1, "mode": "add"},
            )[0]
            == 200
        )
        add2_status, _, add2_data = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=user_headers,
            body={"variant_id": variant_id, "quantity": 1, "mode": "add"},
        )
        assert add2_status == 200
        assert add2_data["items"][0]["quantity"] == 2

        no_addr_status, _, no_addr_data = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=user_headers,
            body={"fulfillment_type": "delivery", "payment_method": "online_card"},
        )
        assert no_addr_status == 400
        assert "Оберіть місто" in no_addr_data["detail"]

        # 3. Створюємо онлайн-замовлення, симулюємо прострочення 15 хв і оплачуємо
        ord_status, _, ord_data = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=user_headers,
            body={
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "carrier": "NovaPoshta",
                "delivery_city": "м. Київ, Київська обл.",
                "delivery_branch": "Відділення №15",
                "save_address": False,
            },
        )
        assert ord_status == 201
        order_id = ord_data["order"]["id"]
        created_order_ids.append(order_id)

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE orders
                SET reserved_until = now() - interval '2 minutes'
                WHERE id = %s
                """,
                (order_id,),
            )

        pay_exp_status, _, pay_exp_data = _asgi_request(
            "POST",
            f"/api/v1/orders/{order_id}/pay",
            headers=user_headers,
            body={"outcome": "approve"},
        )
        assert pay_exp_status == 409
        assert "15 хв" in pay_exp_data["detail"]

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT status FROM orders WHERE id = %s", (order_id,))
            assert cur.fetchone()["status"] == "expired"

        # 4. Перевіряємо блокування lockout (429) після 5 невдалих паролів
        for _ in range(5):
            bad_status, _, _ = _asgi_request(
                "POST",
                "/api/v1/auth/login",
                body={"email": temp_email, "password": "wrong-password"},
            )
            assert bad_status == 401

        locked_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": temp_email, "password": "secret-pass-123"},
        )
        assert locked_status == 429
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            if created_order_ids:
                cur.execute(
                    """
                    DELETE FROM outbox_events
                    WHERE (aggregate_type = 'order' AND aggregate_id = ANY(%s))
                       OR (payload_json->>'order_id')::bigint = ANY(%s)
                    """,
                    (created_order_ids, created_order_ids),
                )
                cur.execute(
                    "DELETE FROM orders WHERE id = ANY(%s)", (created_order_ids,)
                )
            if temp_user_id is not None:
                cur.execute("DELETE FROM users WHERE id = %s", (temp_user_id,))


def test_saved_addresses_crud_idor_and_streets_endpoint():
    """Перевірити CRUD збережених адрес із захистом IDOR та ендпоінт вулиць НП."""
    owner_email = f"addr.owner.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    other_email = f"addr.other.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    user_ids: list[int] = []
    try:
        # 1. Реєструємо двох незалежних покупців для перевірки IDOR
        s1, _, reg1 = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={"email": owner_email, "password": "password123"},
        )
        s2, _, reg2 = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={"email": other_email, "password": "password123"},
        )
        assert s1 == 201
        assert s2 == 201
        user_ids.extend([reg1["user"]["id"], reg2["user"]["id"]])
        h1 = {"Authorization": f"Bearer {reg1['access_token']}"}
        h2 = {"Authorization": f"Bearer {reg2['access_token']}"}

        # 2. Власник додає дві адреси з ref-кодами й призначає першу основною
        a1_s, _, a1 = _asgi_request(
            "POST",
            "/api/v1/addresses",
            headers=h1,
            body={
                "carrier": "NovaPoshtaCourier",
                "city": "м. Львів, Львівська обл.",
                "city_ref": "e71abb60-4b33-11e4-ab6d-005056801329",
                "branch_or_street": "вул. Дорошенка Петра",
                "street_ref": "f5d05aa9-684c-11e6-8304-00505688561d",
                "building": "15",
                "apartment": "4",
                "recipient_last_name": "Іваненко",
                "recipient_first_name": "Ольга",
                "recipient_phone": "+380671112233",
                "is_default": True,
            },
        )
        assert a1_s == 201
        addr1_id = a1["address"]["id"]
        assert a1["address"]["recipient_last_name"] == "Іваненко"
        assert a1["address"]["building"] == "15"

        a2_s, _, a2 = _asgi_request(
            "POST",
            "/api/v1/addresses",
            headers=h1,
            body={
                "carrier": "NovaPoshta",
                "city": "м. Київ, Київська обл.",
                "branch_or_street": "Відділення №15",
                "recipient_name": "Іваненко Ольга",
                "is_default": True,
            },
        )
        assert a2_s == 201

        # 3. Чужий користувач отримує 404 при спробі видалити чи змінити адресу (IDOR)
        assert (
            _asgi_request("DELETE", f"/api/v1/addresses/{addr1_id}", headers=h2)[0]
            == 404
        )
        assert (
            _asgi_request("PATCH", f"/api/v1/addresses/{addr1_id}/default", headers=h2)[
                0
            ]
            == 404
        )

        # 4. Власник робить addr1 основною, потім видаляє її (addr2 стає основною)
        def_s, _, def_data = _asgi_request(
            "PATCH", f"/api/v1/addresses/{addr1_id}/default", headers=h1
        )
        assert def_s == 200
        assert def_data["address"]["is_default"] is True

        del_s, _, del_data = _asgi_request(
            "DELETE", f"/api/v1/addresses/{addr1_id}", headers=h1
        )
        assert del_s == 200
        assert len(del_data["addresses"]) == 1
        assert del_data["addresses"][0]["is_default"] is True

        # 5. Ендпоінт пошуку вулиць повертає коректний контракт JSON
        st_status, _, st_data = _asgi_request(
            "GET",
            "/api/v1/shipping/streets?settlement_ref="
            "e71abb60-4b33-11e4-ab6d-005056801329&q=Дорошенка",
        )
        assert st_status == 200
        assert "streets" in st_data
        assert "source" in st_data
    finally:
        if user_ids:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = ANY(%s)", (user_ids,))


def _make_minimal_png_bytes(width: int = 8, height: int = 8) -> bytes:
    """Згенерувати валідний мінімальний PNG-файл розміром понад 100 байтів."""

    def _chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(
        b"\x00" + bytes([i * 17 % 255] * (width * 3)) for i in range(height)
    )
    idat = zlib.compress(raw_rows)
    text = b"Comment\x00CORPUS TERRAE QA Studio Upload Test Image"
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"tEXt", text)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def test_collections_lookbooks_merchandiser_studio_and_media_upload():
    """Перевірити M:N колекції, Lookbook із БД, RBAC мерчендайзера, PIM і медіа."""
    lviv_auth = _login("lviv.manager@corpusterrae.ua", "manager2026")
    merch_auth = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    admin_auth = _login("admin@corpusterrae.ua", "admin2026")
    client_auth = _login("client@corpusterrae.ua", "corpus2026")

    lviv_headers = {"Authorization": f"Bearer {lviv_auth['access_token']}"}
    merch_headers = {"Authorization": f"Bearer {merch_auth['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    client_headers = {"Authorization": f"Bearer {client_auth['access_token']}"}

    suffix = uuid.uuid4().hex[:8]
    created_collection_id: int | None = None
    created_product_id: int | None = None
    temp_role_user_id: int | None = None
    uploaded_file_path: Path | None = None

    try:
        # 1. Публічні колекції та Lookbook показують єдину LOT-001 і ховають чернетки
        col_status, _, col_data = _asgi_request("GET", "/api/v1/collections")
        assert col_status == 200
        pub_col_slugs = [c["slug"] for c in col_data["collections"]]
        assert pub_col_slugs == ["lot-001-sutura"]

        lb_status, _, lb_data = _asgi_request("GET", "/api/v1/lookbooks")
        assert lb_status == 200
        assert len(lb_data["lookbooks"]) == 6
        assert lb_data["lookbooks"][0]["index"] == "01"
        assert lb_data["lookbooks"][0]["collection_slug"] == "lot-001-sutura"
        assert len(lb_data["lookbooks"][0]["slugs"]) >= 1

        prod_status, _, prod_data = _asgi_request("GET", "/api/v1/products")
        assert prod_status == 200
        pub_prod_slugs = {p["slug"] for p in prod_data["products"]}
        assert "obsidian-storm-poncho" not in pub_prod_slugs
        assert "feldspar-ripstop-shorts" not in pub_prod_slugs
        assert all(p["status"] == "published" for p in prod_data["products"])
        assert all("collections" in p for p in prod_data["products"])

        assert _asgi_request("GET", "/api/v1/products/obsidian-storm-poncho")[0] == 404

        col_prod_status, _, col_prod_data = _asgi_request(
            "GET", "/api/v1/products?collection=lot-001-sutura"
        )
        assert col_prod_status == 200
        assert len(col_prod_data["products"]) >= 15

        # 2. Чернетковий SKU неможливо додати до кошика покупця (404)
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT pv.id
                FROM product_variants pv
                JOIN products p ON p.id = pv.product_id
                WHERE p.slug = 'obsidian-storm-poncho'
                LIMIT 1
                """
            )
            draft_variant_id = cur.fetchone()["id"]
            cur.execute("SELECT id FROM categories ORDER BY id LIMIT 1")
            category_id = cur.fetchone()["id"]

        draft_cart_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=client_headers,
            body={"variant_id": draft_variant_id, "quantity": 1, "mode": "set"},
        )
        assert draft_cart_status == 404

        # 3. Separation of Duties: manager -> 403 у Studio; merchandiser -> 403 в Ops
        assert (
            _asgi_request("GET", "/api/v1/studio/overview", headers=lviv_headers)[0]
            == 403
        )
        assert (
            _asgi_request("GET", "/api/v1/studio/overview", headers=client_headers)[0]
            == 403
        )
        assert (
            _asgi_request("GET", "/api/v1/admin/orders", headers=merch_headers)[0]
            == 403
        )
        assert (
            _asgi_request("GET", "/api/v1/admin/users", headers=merch_headers)[0] == 403
        )
        assert _asgi_request("GET", "/api/v1/supply", headers=merch_headers)[0] == 403
        assert _asgi_request("GET", "/api/v1/db/stats", headers=merch_headers)[0] == 403

        # 4. Мерчендайзер відкриває Студію та завантажує валідний PNG у base64
        ov_status, _, ov_data = _asgi_request(
            "GET", "/api/v1/studio/overview", headers=merch_headers
        )
        assert ov_status == 200
        assert any(c["slug"] == "lot-001-sutura" for c in ov_data["collections"])
        assert any(p["slug"] == "obsidian-storm-poncho" for p in ov_data["products"])
        assert len(ov_data["lookbooks"]) == 6
        assert all("product_ids" in lb for lb in ov_data["lookbooks"])
        assert all("subjects" in lb for lb in ov_data["lookbooks"])

        png_bytes = _make_minimal_png_bytes()
        assert len(png_bytes) >= 100
        png_b64 = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
        up_status, _, up_data = _asgi_request(
            "POST",
            "/api/v1/studio/media/upload",
            headers=merch_headers,
            body={
                "filename": "qa-studio.png",
                "content_type": "image/png",
                "data_base64": png_b64,
            },
        )
        assert up_status == 201, f"Media upload failed: {up_data}"
        uploaded_url = up_data["url"]
        assert uploaded_url.startswith("/static/assets/images/uploads/")
        assert uploaded_url.endswith(".png")
        assert up_data["size_bytes"] == len(png_bytes)

        repo_src_dir = Path(__file__).resolve().parents[2] / "src"
        uploaded_file_path = repo_src_dir / uploaded_url.lstrip("/")
        assert uploaded_file_path.exists()

        # Підробка magic bytes (текст із content_type image/png) відхиляється з 400
        fake_b64 = base64.b64encode(b"NOT_A_PNG" * 20).decode("ascii")
        bad_up_status, _, _ = _asgi_request(
            "POST",
            "/api/v1/studio/media/upload",
            headers=merch_headers,
            body={
                "filename": "spoof.png",
                "content_type": "image/png",
                "data_base64": fake_b64,
            },
        )
        assert bad_up_status == 400

        # 5. Мерчендайзер створює чернеткову колекцію, модель, другий SKU й фото
        col_slug = f"qa-capsule-{suffix}"
        prod_slug = f"qa-shell-{suffix}"
        c_status, _, c_data = _asgi_request(
            "POST",
            "/api/v1/studio/collections",
            headers=merch_headers,
            body={
                "code": f"QA-{suffix.upper()}",
                "slug": col_slug,
                "title": f"QA Capsule {suffix}",
                "subtitle": "Тестова капсула Студії",
                "season": "SS27",
                "cover_image_url": uploaded_url,
            },
        )
        assert c_status == 201, f"Collection create failed: {c_data}"
        created_collection_id = c_data["collection"]["id"]
        assert c_data["collection"]["status"] == "draft"

        p_status, _, p_data = _asgi_request(
            "POST",
            "/api/v1/studio/products",
            headers=merch_headers,
            body={
                "category_id": category_id,
                "slug": prod_slug,
                "name": f"Куртка QA Shell {suffix}",
                "description": "Тестова модель PIM-студії",
                "collection_ids": [created_collection_id],
                "variants": [
                    {
                        "sku": f"CT-QA-{suffix.upper()}-M",
                        "size": "M",
                        "color": "Графіт",
                        "weight_grams": 520,
                        "price": "9800.00",
                    }
                ],
            },
        )
        assert p_status == 201, f"Product create failed: {p_data}"
        created_product_id = p_data["product"]["id"]
        assert p_data["product"]["status"] == "draft"
        assert p_data["product"]["collection_ids"] == [created_collection_id]

        # Додаємо другий SKU і перевіряємо, що ініціалізовано 5 рядків inventory по 0
        v_status, _, v_data = _asgi_request(
            "POST",
            f"/api/v1/studio/products/{created_product_id}/variants",
            headers=merch_headers,
            body={
                "sku": f"CT-QA-{suffix.upper()}-L",
                "size": "L",
                "color": "Графіт",
                "weight_grams": 540,
                "price": "9800.00",
            },
        )
        assert v_status == 201
        new_variant_id = v_data["variant"]["id"]
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM inventory WHERE variant_id = %s",
                (new_variant_id,),
            )
            assert cur.fetchone()["cnt"] == 5

        # Без зображення публікація колекції адміном відхиляється 400 з назвою моделі
        no_img_pub_status, _, no_img_pub_data = _asgi_request(
            "POST",
            f"/api/v1/studio/collections/{created_collection_id}/publish",
            headers=admin_headers,
            body={"publish_products": True},
        )
        assert no_img_pub_status == 400
        assert f"Куртка QA Shell {suffix}" in no_img_pub_data["detail"]

        # Мерчендайзер додає завантажене фото й переводить модель у in_review
        img_status, _, img_data = _asgi_request(
            "POST",
            f"/api/v1/studio/products/{created_product_id}/images",
            headers=merch_headers,
            body={"url": uploaded_url, "is_primary": True},
        )
        assert img_status == 201
        assert img_data["image"]["is_primary"] is True

        rev_status, _, rev_data = _asgi_request(
            "PATCH",
            f"/api/v1/studio/products/{created_product_id}",
            headers=merch_headers,
            body={"status": "in_review"},
        )
        assert rev_status == 200
        assert rev_data["product"]["status"] == "in_review"

        # 6. Мерчендайзер отримує 403 при спробі опублікувати модель або колекцію
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/products/{created_product_id}",
                headers=merch_headers,
                body={"status": "published"},
            )[0]
            == 403
        )
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/collections/{created_collection_id}",
                headers=merch_headers,
                body={"status": "published"},
            )[0]
            == 403
        )
        assert (
            _asgi_request(
                "POST",
                f"/api/v1/studio/collections/{created_collection_id}/publish",
                headers=merch_headers,
                body={"publish_products": True},
            )[0]
            == 403
        )

        # 7. Адмін публікує колекцію -> модель і колекція миттєво з'являються на вітрині
        pub_status, _, pub_data = _asgi_request(
            "POST",
            f"/api/v1/studio/collections/{created_collection_id}/publish",
            headers=admin_headers,
            body={"publish_products": True},
        )
        assert pub_status == 200, f"Collection publish failed: {pub_data}"
        assert pub_data["collection"]["status"] == "published"
        assert pub_data["published_products_count"] == 1

        # Мерчендайзер не може відкотити опубліковану колекцію назад у draft (403)
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/collections/{created_collection_id}",
                headers=merch_headers,
                body={"status": "draft"},
            )[0]
            == 403
        )

        live_cols_status, _, live_cols_data = _asgi_request(
            "GET", "/api/v1/collections"
        )
        assert live_cols_status == 200
        assert any(c["slug"] == col_slug for c in live_cols_data["collections"])

        live_prods_status, _, live_prods_data = _asgi_request(
            "GET", f"/api/v1/products?collection={col_slug}"
        )
        assert live_prods_status == 200
        assert [p["slug"] for p in live_prods_data["products"]] == [prod_slug]

        live_detail_status, _, live_detail_data = _asgi_request(
            "GET", f"/api/v1/products/{prod_slug}"
        )
        assert live_detail_status == 200
        assert live_detail_data["product"]["primary_image"] == uploaded_url
        assert any(
            c["slug"] == col_slug for c in live_detail_data["product"]["collections"]
        )

        # Перевіряємо запис події collection.published у outbox_events
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT event_type FROM outbox_events
                WHERE aggregate_type = 'collection' AND aggregate_id = %s
                """,
                (created_collection_id,),
            )
            events = [row["event_type"] for row in cur.fetchall()]
            assert "collection.published" in events

        # 8. Адмін переводить користувача з manager -> merchandiser і location_id=None
        reg_s, _, reg_u = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={
                "email": f"qa.role.{suffix}@corpusterrae.ua",
                "password": "qa-password-123",
            },
        )
        assert reg_s == 201
        temp_role_user_id = reg_u["user"]["id"]

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM locations WHERE code = 'ST-LVIV'")
            lviv_id = cur.fetchone()["id"]

        mgr_s, _, mgr_u = _asgi_request(
            "PATCH",
            f"/api/v1/admin/users/{temp_role_user_id}",
            headers=admin_headers,
            body={"role": "manager", "location_id": lviv_id},
        )
        assert mgr_s == 200
        assert mgr_u["user"]["role"] == "manager"
        assert mgr_u["user"]["location_id"] == lviv_id

        mch_s, _, mch_u = _asgi_request(
            "PATCH",
            f"/api/v1/admin/users/{temp_role_user_id}",
            headers=admin_headers,
            body={"role": "merchandiser", "location_id": lviv_id},
        )
        assert mch_s == 200
        assert mch_u["user"]["role"] == "merchandiser"
        assert mch_u["user"]["location_id"] is None
    finally:
        _cleanup_tokens(
            [
                lviv_auth["user"]["id"],
                merch_auth["user"]["id"],
                admin_auth["user"]["id"],
                client_auth["user"]["id"],
            ]
        )
        if uploaded_file_path is not None:
            uploaded_file_path.unlink(missing_ok=True)
        with get_connection() as conn, conn.cursor() as cur:
            if created_collection_id is not None:
                cur.execute(
                    """
                    DELETE FROM outbox_events
                    WHERE aggregate_type = 'collection' AND aggregate_id = %s
                    """,
                    (created_collection_id,),
                )
            if created_product_id is not None:
                cur.execute("DELETE FROM products WHERE id = %s", (created_product_id,))
            if created_collection_id is not None:
                cur.execute(
                    "DELETE FROM collections WHERE id = %s", (created_collection_id,)
                )
            if temp_role_user_id is not None:
                cur.execute("DELETE FROM users WHERE id = %s", (temp_role_user_id,))


def test_postgresql_defense_in_depth_check_constraints() -> None:
    """Перевірити, що PostgreSQL сам блокує невалідні дані в обхід Pydantic DTO."""
    import psycopg
    import pytest

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = 'client@corpusterrae.ua'")
        client_id = cur.fetchone()["id"]
        cur.execute("SELECT id FROM products ORDER BY id LIMIT 1")
        product_id = cur.fetchone()["id"]
        cur.execute("SELECT id FROM product_variants ORDER BY id LIMIT 1")
        variant_id = cur.fetchone()["id"]

        # 1. Невалідний email без @ відхиляється CHECK-обмеженням users
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO users (email, password_hash, full_name)
                VALUES ('not-an-email', %s, 'Тест')
                """,
                ("a" * 64,),
            )

        # 2. Занадто короткий password_hash (<40 символів) відхиляється БД
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO users (email, password_hash, full_name)
                VALUES ('short.hash@corpusterrae.ua', '123456', 'Тест')
                """
            )

        # 3. Кількість у cart_items понад 50 відхиляється синхронно з CartItemRequest
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO cart_items (user_id, variant_id, quantity)
                VALUES (%s, %s, 99)
                """,
                (client_id, variant_id),
            )

        # 4. XSS-посилання javascript: у product_images відхиляється CHECK-обмеженням
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO product_images (product_id, url)
                VALUES (%s, 'javascript:alert(1)')
                """,
                (product_id,),
            )


def test_guest_order_tracking_and_account_self_service() -> None:
    """Перевірити публічний трекінг замовлення, PATCH /auth/me та зміну пароля."""
    temp_email = f"self.service.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    temp_phone = "+380671234567"
    temp_user_id: int | None = None
    created_order_ids: list[int] = []
    try:
        # 1. Реєструємо покупця й оновлюємо ПІБ та телефон через PATCH /api/v1/auth/me
        reg_status, _, reg_data = _asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={
                "email": temp_email,
                "password": "initial-pass-8",
                "last_name": "Савченко",
                "first_name": "Олег",
                "phone": temp_phone,
            },
        )
        assert reg_status == 201
        temp_user_id = int(reg_data["user"]["id"])
        headers = {"Authorization": f"Bearer {reg_data['access_token']}"}

        upd_status, _, upd_data = _asgi_request(
            "PATCH",
            "/api/v1/auth/me",
            headers=headers,
            body={
                "last_name": "Савченко-Клим",
                "first_name": "Олег",
                "middle_name": "Ігорович",
                "phone": "+380679876543",
            },
        )
        assert upd_status == 200
        assert upd_data["user"]["last_name"] == "Савченко-Клим"
        assert upd_data["user"]["phone"] == "+380679876543"

        # 2. Перевіряємо зміну пароля (невірний поточний -> 401, вірний -> 200)
        bad_pw_s, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/change-password",
            headers=headers,
            body={
                "current_password": "wrong-current-password",
                "new_password": "updated-pass-9",
            },
        )
        assert bad_pw_s == 401

        ok_pw_s, _, ok_pw_d = _asgi_request(
            "POST",
            "/api/v1/auth/change-password",
            headers=headers,
            body={
                "current_password": "initial-pass-8",
                "new_password": "updated-pass-9",
            },
        )
        assert ok_pw_s == 200
        assert ok_pw_d["ok"] is True

        old_login_s, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": temp_email, "password": "initial-pass-8"},
        )
        assert old_login_s == 401
        new_login_s, _, _ = _asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": temp_email, "password": "updated-pass-9"},
        )
        assert new_login_s == 200

        # 3. Створюємо замовлення і тестуємо публічний POST /api/v1/orders/track
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT pv.id FROM product_variants pv
                JOIN inventory i ON i.variant_id = pv.id
                JOIN locations l ON l.id = i.location_id
                WHERE l.code = 'WH-KYIV-HUB' AND i.stock_qty >= 2
                ORDER BY pv.id LIMIT 1
                """
            )
            variant_id = int(cur.fetchone()["id"])

        cart_s, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=headers,
            body={"variant_id": variant_id, "quantity": 1, "mode": "add"},
        )
        assert cart_s == 200

        ord_s, _, ord_d = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=headers,
            body={
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "carrier": "NovaPoshta",
                "delivery_city": "м. Київ, Київська обл.",
                "delivery_branch": "Відділення №12",
                "recipient_phone": "+380679876543",
                "save_address": False,
            },
        )
        assert ord_s == 201
        order_id = int(ord_d["order"]["id"])
        created_order_ids.append(order_id)

        # Публічний трекінг за email (без JWT!) та за телефоном
        track_email_s, _, track_email_d = _asgi_request(
            "POST",
            "/api/v1/orders/track",
            body={"order_id": order_id, "contact": temp_email.upper()},
        )
        assert track_email_s == 200
        assert track_email_d["order_id"] == order_id
        assert track_email_d["delivery_city"] == "м. Київ, Київська обл."
        assert len(track_email_d["items"]) == 1
        assert "customer_email" not in track_email_d
        assert "customer_phone" not in track_email_d
        assert "recipient_phone" not in track_email_d
        assert "Відділення №12" not in str(track_email_d)

        track_phone_s, _, track_phone_d = _asgi_request(
            "POST",
            "/api/v1/orders/track",
            body={"order_id": order_id, "contact": "067 987 65 43"},
        )
        assert track_phone_s == 200
        assert track_phone_d["order_id"] == order_id

        # Анти-перебір: однаковий 404 для чужого контакту й неіснуючого замовлення
        bad_contact_s, _, bad_contact_d = _asgi_request(
            "POST",
            "/api/v1/orders/track",
            body={"order_id": order_id, "contact": "stranger@corpusterrae.ua"},
        )
        missing_order_s, _, missing_order_d = _asgi_request(
            "POST",
            "/api/v1/orders/track",
            body={"order_id": 999999999, "contact": temp_email},
        )
        assert bad_contact_s == 404
        assert missing_order_s == 404
        assert bad_contact_d["detail"] == missing_order_d["detail"]
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            if created_order_ids:
                cur.execute(
                    """
                    DELETE FROM outbox_events
                    WHERE (aggregate_type = 'order' AND aggregate_id = ANY(%s))
                       OR (payload_json->>'order_id')::bigint = ANY(%s)
                    """,
                    (created_order_ids, created_order_ids),
                )
                cur.execute(
                    "DELETE FROM orders WHERE id = ANY(%s)", (created_order_ids,)
                )
            if temp_user_id is not None:
                cur.execute(
                    "DELETE FROM audit_logs WHERE actor_user_id = %s",
                    (temp_user_id,),
                )
                cur.execute("DELETE FROM users WHERE id = %s", (temp_user_id,))
