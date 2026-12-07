"""Інтеграційні тести v0.6.0: фасети, wishlist, промокоди, повтор, аналітика і PIM."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

import pytest

from api import app
from db.connection import get_connection


def _asgi_request(
    method: str,
    path: str,
    *,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict | str]:
    """Виконати реальний ASGI-запит через FastAPI app без зовнішнього клієнта."""
    split = urlsplit(path)
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""

    req_headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    if body is not None:
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(raw_body)).encode("ascii")))
    for key, val in (headers or {}).items():
        req_headers.append((key.lower().encode("latin-1"), val.encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": split.path,
        "raw_path": split.path.encode("utf-8"),
        "query_string": split.query.encode("utf-8"),
        "headers": req_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }

    sent_body = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
            for k, v in message.get("headers", []):
                resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    asyncio.run(app(scope, receive, send))
    raw_resp = b"".join(chunks).decode("utf-8")
    try:
        parsed: dict | str = json.loads(raw_resp) if raw_resp else {}
    except json.JSONDecodeError:
        parsed = raw_resp
    return status_code, resp_headers, parsed


def _login(email: str, password: str) -> dict:
    """Увійти під тестовим акаунтом і повернути токени разом із профілем."""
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


def _find_in_stock_warehouse_variant(min_price: Decimal = Decimal("1000.00")) -> dict:
    """Знайти опублікований SKU із залишком на WH-KYIV-HUB і ціною >= порогу."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT i.location_id,
                   i.variant_id,
                   pv.price,
                   p.id AS product_id,
                   p.slug
            FROM inventory i
            JOIN locations l ON l.id = i.location_id
            JOIN product_variants pv ON pv.id = i.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE l.code = 'WH-KYIV-HUB'
              AND p.is_active = TRUE
              AND p.status = 'published'
              AND pv.price >= %s
              AND (i.stock_qty - i.reserved_qty) >= 2
            ORDER BY i.variant_id
            LIMIT 1
            """,
            (min_price,),
        )
        row = cur.fetchone()
        assert row is not None, "Не знайдено опублікований SKU на WH-KYIV-HUB"
        return {
            "location_id": int(row["location_id"]),
            "variant_id": int(row["variant_id"]),
            "price": Decimal(str(row["price"])),
            "product_id": int(row["product_id"]),
            "slug": str(row["slug"]),
        }


def _cleanup_pending_orders_and_restore_stock(order_ids: list[int]) -> None:
    """Зняти резерв залишків і видалити лише створені тестові замовлення та outbox."""
    if not order_ids:
        return
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        for order_id in order_ids:
            # 1. Якщо замовлення ще тримає резерв у pending — повертаємо reserved_qty
            cur.execute(
                """
                SELECT o.status, s.source_location_id
                FROM orders o
                LEFT JOIN shipments s ON s.order_id = o.id
                WHERE o.id = %s
                """,
                (order_id,),
            )
            row = cur.fetchone()
            if row and row["status"] == "pending" and row["source_location_id"]:
                cur.execute(
                    """
                    SELECT variant_id, quantity
                    FROM order_items
                    WHERE order_id = %s
                    ORDER BY variant_id
                    """,
                    (order_id,),
                )
                for item in cur.fetchall():
                    cur.execute(
                        """
                        UPDATE inventory
                        SET reserved_qty = GREATEST(0, reserved_qty - %s)
                        WHERE location_id = %s AND variant_id = %s
                        """,
                        (
                            item["quantity"],
                            row["source_location_id"],
                            item["variant_id"],
                        ),
                    )

            # 2. Видаляємо пов'язані події outbox та сам рядок замовлення
            cur.execute(
                """
                DELETE FROM outbox_events
                WHERE (aggregate_type = 'order' AND aggregate_id = %s)
                   OR payload_json ->> 'order_id' = %s
                """,
                (order_id, str(order_id)),
            )
            cur.execute("DELETE FROM orders WHERE id = %s", (order_id,))


# --- 1. ФАСЕТНИЙ КАТАЛОГ, ПАГІНАЦІЯ І LOOKBOOK НА PDP ---


def test_faceted_catalog_pagination_sorting_and_pdp_lookbooks() -> None:
    """Перевірити пагінацію, сортування price_asc, фасетні фільтри й PDP Lookbooks."""
    # 1. Act: запитуємо першу сторінку каталогу з лімітом 5 і сортуванням за ціною
    st1, _, page1 = _asgi_request(
        "GET", "/api/v1/products?limit=5&page=1&sort=price_asc"
    )
    assert st1 == 200
    assert len(page1["products"]) <= 5
    assert page1["page"] == 1
    assert page1["limit"] == 5
    assert page1["total"] >= 15
    assert page1["total_pages"] >= 3

    facets = page1["facets"]
    for facet_key in ("sizes", "colors", "min_price", "max_price", "locations"):
        assert facet_key in facets
    assert len(facets["sizes"]) > 0
    assert len(facets["colors"]) > 0
    assert facets["min_price"] > 0
    assert facets["max_price"] >= facets["min_price"]
    assert len(facets["locations"]) >= 5

    # 2. Assert: товари на сторінці 1 відсортовані за зростанням мінімальної ціни SKU
    min_prices_p1 = [
        min(v["price"] for v in prod["variants"]) for prod in page1["products"]
    ]
    assert min_prices_p1 == sorted(min_prices_p1)

    # Перевіряємо сторінку 2 на відсутність перетину й збереження порядку цін
    st2, _, page2 = _asgi_request(
        "GET", "/api/v1/products?limit=5&page=2&sort=price_asc"
    )
    assert st2 == 200
    ids_p1 = {prod["id"] for prod in page1["products"]}
    ids_p2 = {prod["id"] for prod in page2["products"]}
    assert ids_p1.isdisjoint(ids_p2)
    min_prices_p2 = [
        min(v["price"] for v in prod["variants"]) for prod in page2["products"]
    ]
    assert min_prices_p2 == sorted(min_prices_p2)
    assert min_prices_p2[0] >= min_prices_p1[-1]

    # 3. Act & Assert: комбінована фасетна фільтрація (розмір L + в наявності + ціна)
    st_f, _, filtered = _asgi_request(
        "GET",
        "/api/v1/products?size=L&in_stock=true&min_price=1000&max_price=25000",
    )
    assert st_f == 200
    assert len(filtered["products"]) >= 1
    for prod in filtered["products"]:
        matching_variants = [
            v
            for v in prod["variants"]
            if v["size"].lower() == "l"
            and 1000.0 <= v["price"] <= 25000.0
            and v["total_available_qty"] > 0
        ]
        assert matching_variants, (
            f"Товар {prod['slug']} не має SKU, що задовольняє усі фасети фільтра"
        )

    # 4. Act & Assert: детальна картка PDP включає список lookbooks
    lb_status, _, lb_data = _asgi_request("GET", "/api/v1/lookbooks")
    assert lb_status == 200
    assert len(lb_data["lookbooks"]) >= 1
    sample_slug = lb_data["lookbooks"][0]["slugs"][0]

    pdp_status, _, pdp_data = _asgi_request("GET", f"/api/v1/products/{sample_slug}")
    assert pdp_status == 200
    assert "lookbooks" in pdp_data
    assert isinstance(pdp_data["lookbooks"], list)
    assert len(pdp_data["lookbooks"]) >= 1
    assert pdp_data["product"]["lookbooks"] == pdp_data["lookbooks"]
    first_lb = pdp_data["lookbooks"][0]
    assert {"id", "code", "title", "image_url"} <= set(first_lb.keys())


# --- 2. WISHLIST CRUD + AUTH + IDOR ---


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/wishlist"),
        ("POST", "/api/v1/wishlist/1"),
        ("DELETE", "/api/v1/wishlist/1"),
    ],
)
def test_wishlist_blocks_anonymous_with_401(method: str, path: str) -> None:
    """Неавторизовані запити до wishlist завжди отримують 401 Unauthorized."""
    status, _, _ = _asgi_request(method, path)
    assert status == 401


def test_wishlist_crud_idempotency_idor_and_draft_404() -> None:
    """Перевірити ідемпотентний wishlist CRUD, ізоляцію IDOR і 404 на чернетки."""
    # 1. Arrange: авторизуємо покупця та іншого юзера, знаходимо published і draft ID
    customer = _login("client@corpusterrae.ua", "corpus2026")
    other = _login("lviv.manager@corpusterrae.ua", "manager2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    cust_id = int(customer["user"]["id"])

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id FROM products
            WHERE status = 'published' AND is_active = TRUE
            ORDER BY id
            LIMIT 1
            """
        )
        pub_product_id = int(cur.fetchone()["id"])
        cur.execute(
            """
            SELECT id FROM products
            WHERE status = 'draft'
            ORDER BY id
            LIMIT 1
            """
        )
        draft_product_id = int(cur.fetchone()["id"])

    try:
        # 2. Act & Assert: подвійний POST одного товару ідемпотентний (без дубліката)
        st_add1, _, add1 = _asgi_request(
            "POST", f"/api/v1/wishlist/{pub_product_id}", headers=cust_headers
        )
        st_add2, _, add2 = _asgi_request(
            "POST", f"/api/v1/wishlist/{pub_product_id}", headers=cust_headers
        )
        assert st_add1 == 200 and add1["saved"] is True
        assert st_add2 == 200 and add2["saved"] is True
        assert add2["product_ids"].count(pub_product_id) == 1

        # 3. GET повертає картку збереженого товару
        st_get, _, wl = _asgi_request("GET", "/api/v1/wishlist", headers=cust_headers)
        assert st_get == 200
        assert pub_product_id in wl["product_ids"]
        assert any(item["id"] == pub_product_id for item in wl["items"])

        # 4. IDOR: інший користувач не може видалити позицію з wishlist покупця
        st_idor, _, _ = _asgi_request(
            "DELETE", f"/api/v1/wishlist/{pub_product_id}", headers=other_headers
        )
        assert st_idor == 200
        st_still, _, wl_still = _asgi_request(
            "GET", "/api/v1/wishlist", headers=cust_headers
        )
        assert st_still == 200
        assert pub_product_id in wl_still["product_ids"]

        # 5. DELETE від власника видаляє позицію з wishlist
        st_del, _, deleted = _asgi_request(
            "DELETE", f"/api/v1/wishlist/{pub_product_id}", headers=cust_headers
        )
        assert st_del == 200 and deleted["saved"] is False
        assert pub_product_id not in deleted["product_ids"]

        st_after, _, wl_after = _asgi_request(
            "GET", "/api/v1/wishlist", headers=cust_headers
        )
        assert st_after == 200
        assert pub_product_id not in wl_after["product_ids"]

        # 6. Неіснуючий та чернетковий товари повертають 404 Not Found
        assert (
            _asgi_request("POST", "/api/v1/wishlist/999999999", headers=cust_headers)[0]
            == 404
        )
        assert (
            _asgi_request(
                "POST", f"/api/v1/wishlist/{draft_product_id}", headers=cust_headers
            )[0]
            == 404
        )
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM wishlist_items
                WHERE user_id = %s AND product_id = %s
                """,
                (cust_id, pub_product_id),
            )
        _cleanup_tokens([cust_id, int(other["user"]["id"])])


# --- 3. ДВИЖОК ПРОМОКОДІВ E2E + АТОМАРНИЙ ЛІМІТ + ADMIN CRUD + RBAC ---


def test_promo_engine_e2e_atomic_limit_admin_crud_and_rbac() -> None:
    """Перевірити RBAC адмін-промо, гостьову валідацію, атомарний ліміт і toggle."""
    # 1. Arrange: авторизуємо покупця й адміна, готуємо унікальний код і товар зі складу
    customer = _login("client@corpusterrae.ua", "corpus2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    cust_id = int(customer["user"]["id"])
    admin_id = int(admin["user"]["id"])
    variant = _find_in_stock_warehouse_variant(min_price=Decimal("1000.00"))

    suffix = uuid.uuid4().hex[:8].upper()
    promo_code = f"QA-V060-{suffix}"
    valid_until = (datetime.now(UTC) + timedelta(days=7)).isoformat()
    created_promo_id: int | None = None
    created_order_ids: list[int] = []

    try:
        # 2. RBAC: звичайний покупець отримує 403 при спробі створити промокод
        cust_promo_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/admin/promos",
            headers=cust_headers,
            body={
                "code": promo_code,
                "discount_type": "fixed",
                "discount_value": "500.00",
                "valid_until": valid_until,
                "max_uses": 1,
                "per_user_limit": 1,
            },
        )
        assert cust_promo_st == 403

        # 3. Адмін створює унікальний тестовий промокод із max_uses=1, per_user_limit=1
        create_st, _, created = _asgi_request(
            "POST",
            "/api/v1/admin/promos",
            headers=admin_headers,
            body={
                "code": f"  {promo_code.lower()}  ",
                "discount_type": "fixed",
                "discount_value": "500.00",
                "min_order_total": "0.00",
                "valid_until": valid_until,
                "is_active": True,
                "max_uses": 1,
                "per_user_limit": 1,
            },
        )
        assert create_st == 201, f"Promo create failed: {created}"
        promo = created["promo"]
        created_promo_id = int(promo["id"])
        assert promo["code"] == promo_code
        assert promo["discount_value"] == 500.0
        assert promo["max_uses"] == 1
        assert promo["per_user_limit"] == 1
        assert promo["used_count"] == 0

        # 4. Неавторизований гість перевіряє промокод → 200 і знижка 500.0 грн
        guest_st, _, guest_val = _asgi_request(
            "POST",
            "/api/v1/cart/validate-promo",
            body={"code": promo_code.lower(), "subtotal": "2500.00"},
        )
        assert guest_st == 200
        assert guest_val["valid"] is True
        assert guest_val["code"] == promo_code
        assert guest_val["discount_amount"] == 500.0
        assert guest_val["error"] is None

        # 5. Покупець оформлює замовлення з промокодом → 201 і used_count стає 1
        cart_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=cust_headers,
            body={"variant_id": variant["variant_id"], "quantity": 1, "mode": "set"},
        )
        assert cart_st == 200

        ord_st, _, ord_data = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "promo_code": promo_code,
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "carrier": "NovaPoshta",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "recipient_first_name": "Тест",
                "recipient_last_name": "Промо",
                "idempotency_key": f"qa-promo-1-{uuid.uuid4().hex[:10]}",
            },
        )
        assert ord_st == 201, f"Promo checkout failed: {ord_st} {ord_data}"
        order = ord_data["order"]
        created_order_ids.append(int(order["id"]))
        assert order["promo_code"] == promo_code
        assert order["discount_amount"] == 500.0

        list_st, _, list_data = _asgi_request(
            "GET", "/api/v1/admin/promos", headers=admin_headers
        )
        assert list_st == 200
        matched = next(p for p in list_data["promos"] if p["id"] == created_promo_id)
        assert matched["used_count"] == 1

        # 6. Повторна валідація фіксує вичерпаний ліміт, а 2-й чекаут повертає 400
        val2_st, _, val2 = _asgi_request(
            "POST",
            "/api/v1/cart/validate-promo",
            headers=cust_headers,
            body={"code": promo_code, "subtotal": "2500.00"},
        )
        assert val2_st == 200
        assert val2["valid"] is False
        assert val2["discount_amount"] == 0.0
        assert "вичерпано" in str(val2["error"]).lower()

        cart2_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=cust_headers,
            body={"variant_id": variant["variant_id"], "quantity": 1, "mode": "set"},
        )
        assert cart2_st == 200

        ord2_st, _, ord2_err = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "promo_code": promo_code,
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "carrier": "NovaPoshta",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "recipient_first_name": "Тест",
                "recipient_last_name": "Промо",
                "idempotency_key": f"qa-promo-2-{uuid.uuid4().hex[:10]}",
            },
        )
        assert ord2_st == 400, f"Second checkout must fail with 400: {ord2_err}"
        assert "вичерпано" in str(ord2_err.get("detail", "")).lower()

        # 7. Адмін деактивує промокод через PATCH /api/v1/admin/promos/{id} → 200
        patch_st, _, patched = _asgi_request(
            "PATCH",
            f"/api/v1/admin/promos/{created_promo_id}",
            headers=admin_headers,
            body={"is_active": False},
        )
        assert patch_st == 200
        assert patched["promo"]["is_active"] is False

        val3_st, _, val3 = _asgi_request(
            "POST",
            "/api/v1/cart/validate-promo",
            body={"code": promo_code, "subtotal": "2500.00"},
        )
        assert val3_st == 200
        assert val3["valid"] is False
        assert "деактивовано" in str(val3["error"]).lower()
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND variant_id = %s",
                (cust_id, variant["variant_id"]),
            )
        _cleanup_pending_orders_and_restore_stock(created_order_ids)
        if created_promo_id is not None:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM promo_codes WHERE id = %s", (created_promo_id,)
                )
        _cleanup_tokens([cust_id, admin_id])


# --- 4. ПОВТОР ЗАМОВЛЕННЯ + ЗАХИСТ ВІД IDOR ---


def test_repeat_order_adds_items_to_cart_and_blocks_idor() -> None:
    """Покупець повторює власне замовлення у кошик, а чужий користувач отримує 404."""
    # 1. Arrange: авторизуємо покупця й іншого користувача та створюємо замовлення
    customer = _login("client@corpusterrae.ua", "corpus2026")
    other = _login("lviv.manager@corpusterrae.ua", "manager2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    cust_id = int(customer["user"]["id"])
    other_id = int(other["user"]["id"])
    variant = _find_in_stock_warehouse_variant(min_price=Decimal("500.00"))
    created_order_ids: list[int] = []

    try:
        st_cart, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            headers=cust_headers,
            body={"variant_id": variant["variant_id"], "quantity": 1, "mode": "set"},
        )
        assert st_cart == 200

        st_ord, _, ord_data = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "carrier": "NovaPoshta",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "recipient_first_name": "Тест",
                "recipient_last_name": "Повтор",
                "idempotency_key": f"qa-repeat-{uuid.uuid4().hex[:10]}",
            },
        )
        assert st_ord == 201, f"Order setup for repeat failed: {ord_data}"
        own_order_id = int(ord_data["order"]["id"])
        created_order_ids.append(own_order_id)

        # 2. Act: покупець повторює власне замовлення
        rep_st, _, rep_data = _asgi_request(
            "POST",
            f"/api/v1/orders/{own_order_id}/repeat",
            headers=cust_headers,
        )

        # 3. Assert: SKU додано в кошик і підтверджено через GET /api/v1/cart
        assert rep_st == 200
        assert rep_data["order_id"] == own_order_id
        assert rep_data["added_count"] >= 1
        assert rep_data["skipped"] == []
        assert any(
            item["variant_id"] == variant["variant_id"]
            for item in rep_data["cart"]["items"]
        )

        cart_check_st, _, cart_check = _asgi_request(
            "GET", "/api/v1/cart", headers=cust_headers
        )
        assert cart_check_st == 200
        assert any(
            item["variant_id"] == variant["variant_id"] for item in cart_check["items"]
        )

        # 4. Негативні інваріанти: інший користувач → 404 (IDOR), анонім → 401
        idor_st, _, _ = _asgi_request(
            "POST",
            f"/api/v1/orders/{own_order_id}/repeat",
            headers=other_headers,
        )
        assert idor_st == 404

        anon_st, _, _ = _asgi_request("POST", f"/api/v1/orders/{own_order_id}/repeat")
        assert anon_st == 401
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND variant_id = %s",
                (cust_id, variant["variant_id"]),
            )
        _cleanup_pending_orders_and_restore_stock(created_order_ids)
        _cleanup_tokens([cust_id, other_id])


# --- 5. RBAC ТА КОНТРАКТ АНАЛІТИКИ Й БАНКІВСЬКОЇ ЗВІРКИ ---


@pytest.mark.parametrize(
    ("credentials", "expected_analytics", "expected_reconciliation"),
    [
        (None, 401, 401),
        (("client@corpusterrae.ua", "corpus2026"), 403, 403),
        (("studio.merchandiser@corpusterrae.ua", "studio2026"), 403, 403),
        (("lviv.manager@corpusterrae.ua", "manager2026"), 200, 403),
        (("admin@corpusterrae.ua", "admin2026"), 200, 200),
    ],
)
def test_analytics_and_reconciliation_rbac_matrix(
    credentials: tuple[str, str] | None,
    expected_analytics: int,
    expected_reconciliation: int,
) -> None:
    """Параметризована RBAC-матриця для /admin/analytics і /admin/reconciliation."""
    # 1. Arrange: готуємо заголовки авторизації відповідно до ролі
    headers: dict[str, str] | None = None
    user_ids: list[int] = []
    auth_user: dict | None = None
    if credentials is not None:
        auth = _login(credentials[0], credentials[1])
        headers = {"Authorization": f"Bearer {auth['access_token']}"}
        auth_user = auth["user"]
        user_ids.append(int(auth_user["id"]))

    try:
        # 2. Act: перевіряємо обидва ендпоінти
        an_st, _, an_data = _asgi_request(
            "GET", "/api/v1/admin/analytics", headers=headers
        )
        rec_st, _, rec_data = _asgi_request(
            "GET", "/api/v1/admin/reconciliation", headers=headers
        )

        # 3. Assert: звіряємо HTTP-статуси та структуру корисних відповідей
        assert an_st == expected_analytics
        assert rec_st == expected_reconciliation

        if expected_analytics == 200 and auth_user is not None:
            for key in (
                "kpi",
                "by_channel",
                "by_location",
                "top_products",
                "low_stock_alerts",
            ):
                assert key in an_data
            assert {
                "gmv_paid",
                "orders_total",
                "orders_paid",
                "orders_refunded",
                "aov",
                "refund_rate_pct",
            } <= set(an_data["kpi"].keys())
            if auth_user["role"] == "manager":
                assert an_data["scope_location_id"] == auth_user["location_id"]
                assert all(
                    loc["location_id"] == auth_user["location_id"]
                    for loc in an_data["by_location"]
                )
            else:
                assert an_data["scope_location_id"] is None
                assert len(an_data["by_location"]) >= 5

        if expected_reconciliation == 200:
            for key in (
                "bank_online",
                "checked_count",
                "mismatches",
                "pending_retries",
            ):
                assert key in rec_data
            assert isinstance(rec_data["bank_online"], bool)
            assert isinstance(rec_data["checked_count"], int)
            assert isinstance(rec_data["mismatches"], list)
            assert isinstance(rec_data["pending_retries"], list)
    finally:
        _cleanup_tokens(user_ids)


def test_manager_analytics_blocks_foreign_location_with_403() -> None:
    """Менеджер Львова отримує 403 при спробі переглянути аналітику Києва."""
    # 1. Arrange: логін менеджера Львова і пошук ID простору Києва
    lviv = _login("lviv.manager@corpusterrae.ua", "manager2026")
    lviv_headers = {"Authorization": f"Bearer {lviv['access_token']}"}
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM locations WHERE code = 'ST-KYIV'")
        kyiv_loc_id = int(cur.fetchone()["id"])

    try:
        # 2. Act & Assert: запит аналітики чужої локації блокується 403
        st, _, _ = _asgi_request(
            "GET",
            f"/api/v1/admin/analytics?location_id={kyiv_loc_id}",
            headers=lviv_headers,
        )
        assert st == 403
    finally:
        _cleanup_tokens([int(lviv["user"]["id"])])


# --- 6. PIM STUDIO: ОНОВЛЕННЯ SKU-ВАРІАНТА ТА LOOKBOOK CRUD ---


@pytest.mark.parametrize(
    ("credentials", "expected_status"),
    [
        (None, 401),
        (("client@corpusterrae.ua", "corpus2026"), 403),
        (("lviv.manager@corpusterrae.ua", "manager2026"), 403),
    ],
)
def test_studio_variant_and_lookbook_rbac_blocks_unauthorized_roles(
    credentials: tuple[str, str] | None,
    expected_status: int,
) -> None:
    """Анонім, покупець і менеджер не мають доступу до редагування SKU та Lookbook."""
    headers: dict[str, str] | None = None
    user_ids: list[int] = []
    if credentials is not None:
        auth = _login(credentials[0], credentials[1])
        headers = {"Authorization": f"Bearer {auth['access_token']}"}
        user_ids.append(int(auth["user"]["id"]))

    try:
        st_var, _, _ = _asgi_request(
            "PATCH",
            "/api/v1/studio/variants/1",
            headers=headers,
            body={"price": "9999.00"},
        )
        st_lb, _, _ = _asgi_request(
            "POST",
            "/api/v1/studio/lookbooks",
            headers=headers,
            body={
                "collection_id": 1,
                "code": "QA-DENIED",
                "title": "Заборонений кадр",
                "image_url": "/static/assets/images/ct-terroni-shell.png",
            },
        )
        assert st_var == expected_status
        assert st_lb == expected_status
    finally:
        _cleanup_tokens(user_ids)


def test_pim_studio_variant_update_and_lookbook_crud() -> None:
    """Мерчендайзер оновлює ціну чернеткового SKU та створює/оновлює образ Lookbook."""
    # 1. Arrange: авторизуємося мерчендайзером і знаходимо чернетковий SKU + колекцію
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    merch_headers = {"Authorization": f"Bearer {merch['access_token']}"}
    merch_id = int(merch["user"]["id"])

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT pv.id, pv.price
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            WHERE p.status = 'draft'
            ORDER BY pv.id
            LIMIT 1
            """
        )
        draft_var = cur.fetchone()
        assert draft_var is not None, "Не знайдено чернетковий SKU для тесту PIM"
        draft_variant_id = int(draft_var["id"])
        original_price = Decimal(str(draft_var["price"])).quantize(Decimal("0.01"))

        cur.execute(
            """
            SELECT id FROM collections
            WHERE status = 'published'
            ORDER BY id
            LIMIT 1
            """
        )
        collection_id = int(cur.fetchone()["id"])

        cur.execute(
            """
            SELECT id FROM products
            WHERE status = 'published' AND is_active = TRUE
            ORDER BY id
            LIMIT 2
            """
        )
        pub_ids = [int(row["id"]) for row in cur.fetchall()]
        assert len(pub_ids) == 2

    suffix = uuid.uuid4().hex[:8].upper()
    updated_price = (original_price + Decimal("150.00")).quantize(Decimal("0.01"))
    created_lookbook_id: int | None = None

    try:
        # 2. Act & Assert: оновлюємо ціну чернеткового SKU через PATCH /studio/variants
        var_st, _, var_data = _asgi_request(
            "PATCH",
            f"/api/v1/studio/variants/{draft_variant_id}",
            headers=merch_headers,
            body={"price": str(updated_price)},
        )
        assert var_st == 200, f"Variant update failed: {var_data}"
        assert var_data["variant"]["id"] == draft_variant_id
        assert var_data["variant"]["price"] == float(updated_price)

        # Неіснуючий варіант повертає 404
        assert (
            _asgi_request(
                "PATCH",
                "/api/v1/studio/variants/999999999",
                headers=merch_headers,
                body={"price": "5000.00"},
            )[0]
            == 404
        )

        # 3. Act & Assert: створюємо тестовий Lookbook через POST /studio/lookbooks
        lb_create_st, _, lb_created = _asgi_request(
            "POST",
            "/api/v1/studio/lookbooks",
            headers=merch_headers,
            body={
                "collection_id": collection_id,
                "code": f"QA-LB-{suffix}",
                "title": f"QA Lookbook {suffix}",
                "subtitle": "Тестова сцена PIM",
                "image_url": "/static/assets/images/ct-terroni-shell.png",
                "sort_order": 99,
                "is_active": True,
                "product_ids": [pub_ids[0]],
            },
        )
        assert lb_create_st == 201, f"Lookbook create failed: {lb_created}"
        lb = lb_created["lookbook"]
        created_lookbook_id = int(lb["id"])
        assert lb["code"] == f"QA-LB-{suffix}"
        assert lb["is_active"] is True
        assert lb["product_ids"] == [pub_ids[0]]

        # 4. Act & Assert: оновлюємо Lookbook (назва, is_active, M:N product_ids)
        lb_patch_st, _, lb_updated = _asgi_request(
            "PATCH",
            f"/api/v1/studio/lookbooks/{created_lookbook_id}",
            headers=merch_headers,
            body={
                "title": f"QA Lookbook Updated {suffix}",
                "is_active": False,
                "product_ids": [pub_ids[0], pub_ids[1]],
            },
        )
        assert lb_patch_st == 200, f"Lookbook update failed: {lb_updated}"
        assert lb_updated["lookbook"]["title"] == f"QA Lookbook Updated {suffix}"
        assert lb_updated["lookbook"]["is_active"] is False
        assert lb_updated["lookbook"]["product_ids"] == [pub_ids[0], pub_ids[1]]

        # Неіснуючий Lookbook повертає 404
        assert (
            _asgi_request(
                "PATCH",
                "/api/v1/studio/lookbooks/999999999",
                headers=merch_headers,
                body={"title": "Неіснуючий"},
            )[0]
            == 404
        )
    finally:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE product_variants SET price = %s WHERE id = %s",
                (original_price, draft_variant_id),
            )
            if created_lookbook_id is not None:
                cur.execute(
                    "DELETE FROM lookbooks WHERE id = %s", (created_lookbook_id,)
                )
        _cleanup_tokens([merch_id])
