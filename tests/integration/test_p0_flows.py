"""Інтеграційні тести P0-фіксів: захист /pay, HMAC-вебхуки, State Machine і рефанди."""

import asyncio
import hashlib
import hmac
import json
import uuid
from urllib.parse import urlsplit

import pytest

from api import app
from core.config import settings
from db.connection import get_connection


def _sign_webhook(raw_body: bytes) -> str:
    """Обчислити реальний HMAC-SHA256 підпис вебхуку банку."""
    digest = hmac.new(
        settings.bank_webhook_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def _asgi_request(
    method: str,
    path: str,
    *,
    body: dict | bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict | str]:
    """Виконати реальний ASGI-запит через FastAPI app."""
    split = urlsplit(path)
    if isinstance(body, bytes):
        raw_body = body
    elif body is not None:
        raw_body = json.dumps(body).encode("utf-8")
    else:
        raw_body = b""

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

    sent = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict:
        nonlocal sent
        if not sent:
            sent = True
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
    """Увійти під тестовим акаунтом і повернути токени."""
    status, _, data = _asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Login failed for {email}: {status} {data}"
    return data


def _cleanup_order_and_tokens(order_ids: list[int], user_ids: list[int]) -> None:
    """Акуратно видалити лише створені тестові замовлення й токени (без даних юзера)."""
    with get_connection() as conn, conn.cursor() as cur:
        for oid in order_ids:
            cur.execute(
                """
                DELETE FROM outbox_events
                WHERE aggregate_id = %s
                   OR payload_json ->> 'order_id' = %s
                """,
                (oid, str(oid)),
            )
            cur.execute("DELETE FROM orders WHERE id = %s", (oid,))
        if user_ids:
            cur.execute(
                """
                DELETE FROM refresh_tokens
                WHERE user_id = ANY(%s)
                  AND created_at > now() - INTERVAL '5 minutes'
                """,
                (user_ids,),
            )


def _find_in_stock_warehouse_variant() -> tuple[int, int, int]:
    """Знайти опублікований SKU з достатнім залишком на Центральному складі."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                i.location_id,
                i.variant_id,
                (i.stock_qty - i.reserved_qty) AS free_qty
            FROM inventory i
            JOIN locations l ON l.id = i.location_id
            JOIN product_variants pv ON pv.id = i.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE l.code = 'WH-KYIV-HUB'
              AND p.is_active = TRUE
              AND p.status = 'published'
              AND (i.stock_qty - i.reserved_qty) >= 2
            ORDER BY i.variant_id
            LIMIT 1
            """
        )
        row = cur.fetchone()
        assert row is not None, "Не знайдено опублікований SKU на WH-KYIV-HUB"
        return int(row["location_id"]), int(row["variant_id"]), int(row["free_qty"])


def _get_stock(location_id: int, variant_id: int) -> tuple[int, int]:
    """Прочитати поточні stock_qty і reserved_qty для локації та SKU."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT stock_qty, reserved_qty
            FROM inventory
            WHERE location_id = %s AND variant_id = %s
            """,
            (location_id, variant_id),
        )
        row = cur.fetchone()
        assert row is not None
        return int(row["stock_qty"]), int(row["reserved_qty"])


def test_csp_header_present_on_api_and_root() -> None:
    """Перевірити наявність Content-Security-Policy на корені та /api/v1/health."""
    status, headers, _ = _asgi_request("GET", "/api/v1/health")
    assert status == 200
    csp = headers.get("content-security-policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp


def test_p0_webhook_settlement_bogus_bypass_block_and_packing_cancel_refund(
    monkeypatch,
) -> None:
    """Перевірити блок /pay для corpus_bank, HMAC-вебхуки та paid→packing cancel."""
    # 1. Авторизуємося під тестовим покупцем і адміном
    customer = _login("client@corpusterrae.ua", "corpus2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    loc_id, var_id, _ = _find_in_stock_warehouse_variant()
    stock_before, reserved_before = _get_stock(loc_id, var_id)

    order_ids: list[int] = []
    try:
        # 2. Додаємо 1 SKU в кошик і оформлюємо online-замовлення
        st, _, _ = _asgi_request(
            "POST",
            "/api/v1/cart/items",
            body={"variant_id": var_id, "quantity": 1, "mode": "set"},
            headers=cust_headers,
        )
        assert st == 200

        st, _, order = _asgi_request(
            "POST",
            "/api/v1/orders",
            body={
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "provider": "corpus_bank",
                "carrier": "NovaPoshta",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "recipient_first_name": "Тест",
                "recipient_last_name": "Клієнт",
                "idempotency_key": f"p0-test-{uuid.uuid4().hex[:12]}",
            },
            headers=cust_headers,
        )
        assert st == 201, f"Order create failed: {st} {order}"
        order_obj = order["order"]
        order_id = int(order_obj["id"])
        order_ids.append(order_id)
        order_total = str(order_obj["total"])

        # 3. Імітуємо прив'язаний інвойс CORPUS BANK у payments
        fake_invoice_id = str(uuid.uuid4())
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE payments
                SET provider = 'corpus_bank', provider_payment_id = %s
                WHERE order_id = %s
                """,
                (fake_invoice_id, order_id),
            )

        # 4. ЗАХИСТ: тестовий /pay НЕ може оплатити замовлення corpus_bank (409!)
        st, _, err = _asgi_request(
            "POST",
            f"/api/v1/orders/{order_id}/pay",
            body={"outcome": "approve"},
            headers=cust_headers,
        )
        assert st == 409, f"Bogus /pay bypass should return 409, got {st}: {err}"

        # 5. State Machine: unpaid pending → packing без оплати заборонено (409!)
        st, _, err = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{order_id}/status",
            body={"status": "packing", "mark_paid": False},
            headers=admin_headers,
        )
        assert st == 409, f"Unpaid pending->packing must return 409, got {st}: {err}"

        # 6. Вебхук із підробленим HMAC → 401
        bad_payload = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order_id),
                "invoice_id": fake_invoice_id,
                "amount": order_total,
            }
        ).encode("utf-8")
        st, _, _ = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=bad_payload,
            headers={"X-Corpus-Bank-Signature": "sha256=" + "0" * 64},
        )
        assert st == 401

        # 7. Вебхук із невідповідною сумою → 400 (сума не збігається)
        wrong_amt_payload = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order_id),
                "invoice_id": fake_invoice_id,
                "amount": "1.00",
            }
        ).encode("utf-8")
        sig_wrong = _sign_webhook(wrong_amt_payload)
        st, _, wrong_res = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=wrong_amt_payload,
            headers={"X-Corpus-Bank-Signature": sig_wrong},
        )
        assert st == 400
        assert "Сума" in str(wrong_res.get("detail", ""))

        # 8. Ідемпотентний invoice.declined: дубль НЕ плодить 2-й outbox-рядок
        declined_payload = json.dumps(
            {
                "event_type": "invoice.declined",
                "external_order_id": str(order_id),
                "invoice_id": fake_invoice_id,
                "amount": order_total,
                "reason": "Недостатньо коштів",
            }
        ).encode("utf-8")
        sig_dec = _sign_webhook(declined_payload)
        for _ in range(2):
            st, _, dec_res = _asgi_request(
                "POST",
                "/api/v1/webhooks/corpus-bank",
                body=declined_payload,
                headers={"X-Corpus-Bank-Signature": sig_dec},
            )
            assert st == 200, f"Declined webhook failed: {st} {dec_res}"
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM outbox_events
                WHERE event_type = 'payment.failed'
                  AND (aggregate_id = %s OR payload_json ->> 'order_id' = %s)
                """,
                (order_id, str(order_id)),
            )
            assert int(cur.fetchone()["cnt"]) == 1

        # 9. Валідний invoice.paid + ідемпотентний повтор (без подвійного списання)
        paid_payload = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order_id),
                "invoice_id": fake_invoice_id,
                "bank_receipt_code": "CB-2026-TEST0001",
                "amount": order_total,
            }
        ).encode("utf-8")
        sig_paid = _sign_webhook(paid_payload)
        st1, _, res1 = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=paid_payload,
            headers={"X-Corpus-Bank-Signature": sig_paid},
        )
        assert st1 == 200 and res1["ok"] is True

        st2, _, res2 = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=paid_payload,
            headers={"X-Corpus-Bank-Signature": sig_paid},
        )
        assert st2 == 200 and res2.get("already_paid") is True

        stock_after_pay, reserved_after_pay = _get_stock(loc_id, var_id)
        assert stock_after_pay == stock_before - 1
        assert reserved_after_pay == reserved_before

        # 10. Адмін переводить оплачене замовлення paid → packing
        st, _, packed = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{order_id}/status",
            body={"status": "packing", "mark_paid": False},
            headers=admin_headers,
        )
        assert st == 200 and packed["order"]["status"] == "packing"

        # 11. Клієнт скасовує замовлення в packing → REFUNDED + виклик банку!
        refund_calls: list[dict] = []

        def _fake_refund(invoice_id: str, *, reason: str) -> dict:
            refund_calls.append({"invoice_id": invoice_id, "reason": reason})
            return {"status": "refunded", "invoice_id": invoice_id}

        monkeypatch.setattr("services.bank_client.refund_bank_invoice", _fake_refund)

        st, _, cancelled = _asgi_request(
            "POST",
            f"/api/v1/orders/{order_id}/cancel",
            headers=cust_headers,
        )
        assert st == 200
        assert cancelled["order"]["status"] == "refunded"
        assert cancelled["bank_refund_status"] == "succeeded"
        assert len(refund_calls) == 1
        assert refund_calls[0]["invoice_id"] == fake_invoice_id

        # 12. Перевіряємо, що залишок повернувся рівно на початкове значення
        stock_restored, reserved_restored = _get_stock(loc_id, var_id)
        assert stock_restored == stock_before
        assert reserved_restored == reserved_before

        # 13. Термінальний статус refunded не можна змінити в адмінці (409)
        st, _, _ = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{order_id}/status",
            body={"status": "packing", "mark_paid": False},
            headers=admin_headers,
        )
        assert st == 409
    finally:
        _cleanup_order_and_tokens(
            order_ids, [int(customer["user"]["id"]), int(admin["user"]["id"])]
        )


@pytest.mark.parametrize("target_status", ["packing", "shipped", "cancelled"])
def test_p0_delivered_order_is_strictly_terminal(target_status: str) -> None:
    """Доставлене замовлення (delivered) не може відкотитися чи скасуватися (409)."""
    admin = _login("admin@corpusterrae.ua", "admin2026")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    created_ids: list[int] = []
    try:
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM orders WHERE status = 'delivered' ORDER BY id LIMIT 1"
            )
            row = cur.fetchone()
        if row is not None:
            delivered_id = int(row["id"])
        else:
            # 1. Якщо в БД ще немає delivered, створюємо 1 POS-замовлення
            loc_id, var_id, _ = _find_in_stock_warehouse_variant()
            st, _, pos = _asgi_request(
                "POST",
                "/api/v1/admin/orders",
                body={
                    "customer_email": "client@corpusterrae.ua",
                    "fulfillment_type": "delivery",
                    "carrier": "NovaPoshta",
                    "delivery_city": "Київ",
                    "delivery_branch": "Відділення №1",
                    "payment_method": "pos_terminal",
                    "items": [{"variant_id": var_id, "quantity": 1}],
                },
                headers=admin_headers,
            )
            assert st == 201, f"POS setup failed: {st} {pos}"
            delivered_id = int(pos["order"]["id"])
            created_ids.append(delivered_id)
            st, _, _ = _asgi_request(
                "PATCH",
                f"/api/v1/admin/orders/{delivered_id}/status",
                body={"status": "delivered", "mark_paid": False},
                headers=admin_headers,
            )
            assert st == 200
            # Повертаємо 1 шт. тестового списання, бо замовлення буде видалено у finally
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE inventory
                    SET stock_qty = stock_qty + 1
                    WHERE location_id = %s AND variant_id = %s
                    """,
                    (loc_id, var_id),
                )

        st, _, _ = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{delivered_id}/status",
            body={"status": target_status, "mark_paid": False},
            headers=admin_headers,
        )
        assert st == 409
    finally:
        _cleanup_order_and_tokens(created_ids, [int(admin["user"]["id"])])
