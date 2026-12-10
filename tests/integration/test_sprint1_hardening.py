"""Регресійні тести Sprint 1 (P0 безпека, Outbox, гонки, LTV, RBAC, промо, seed)."""

import asyncio
import hashlib
import hmac
import json
import threading
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from api import app
from core import config as app_config
from core.exceptions import StoreError
from core.security import hash_password
from db import seed as db_seed
from db.connection import get_connection
from repositories import admin_repo, crm_outbox_repo, order_repo
from services import admin_service, bank_client, outbox_relay
from services.order_service import SANDBOX_PROVIDERS


def _sign_bank_webhook(raw_body: bytes) -> str:
    """Обчислити еталонний HMAC-SHA256 підпис вебхука CORPUS BANK."""
    digest = hmac.new(
        app_config.settings.bank_webhook_secret.encode("utf-8"),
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
    """Виконати реальний HTTP-запит через FastAPI ASGI без зовнішнього сокета."""
    split = urlsplit(path)
    if isinstance(body, bytes):
        raw_body = body
    elif body is not None:
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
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
    raw_resp = b"".join(chunks).decode("utf-8", errors="replace")
    try:
        parsed: dict | str = json.loads(raw_resp) if raw_resp else {}
    except json.JSONDecodeError:
        parsed = raw_resp
    return status_code, resp_headers, parsed


def _login(email: str, password: str) -> dict:
    """Увійти під тестовим акаунтом магазину та повернути токени й профіль."""
    status, _, data = _asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": email, "password": password},
    )
    assert status == 200, f"Login failed for {email}: {status} {data}"
    return data


def _cleanup_tokens(user_ids: list[int]) -> None:
    """Прибрати свіжі тестові refresh-токени без впливу на дані користувача."""
    if not user_ids:
        return
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM refresh_tokens
            WHERE user_id = ANY(%s)
              AND created_at > now() - INTERVAL '5 minutes'
            """,
            (user_ids,),
        )


def _cleanup_orders(order_ids: list[int]) -> None:
    """Акуратно видалити створені тестові замовлення та їхні outbox-події."""
    if not order_ids:
        return
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        for oid in order_ids:
            cur.execute(
                """
                DELETE FROM outbox_events
                WHERE (aggregate_type = 'order' AND aggregate_id = %s)
                   OR payload_json ->> 'order_id' = %s
                """,
                (oid, str(oid)),
            )
            cur.execute("DELETE FROM orders WHERE id = %s", (oid,))


def _find_warehouse_variant(min_free: int = 3) -> tuple[int, int, str, int]:
    """Знайти активний опублікований SKU зі свободним залишком на WH-KYIV-HUB."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT i.location_id, i.variant_id, p.slug, p.id AS product_id
            FROM inventory i
            JOIN locations l ON l.id = i.location_id
            JOIN product_variants pv ON pv.id = i.variant_id
            JOIN products p ON p.id = pv.product_id
            WHERE l.code = 'WH-KYIV-HUB'
              AND pv.is_active = TRUE
              AND p.is_active = TRUE
              AND p.status = 'published'
              AND (i.stock_qty - i.reserved_qty) >= %s
            ORDER BY i.variant_id
            LIMIT 1
            """,
            (min_free,),
        )
        row = cur.fetchone()
        assert row is not None, "Не знайдено опублікований активний SKU на складі"
        return (
            int(row["location_id"]),
            int(row["variant_id"]),
            str(row["slug"]),
            int(row["product_id"]),
        )


def _get_stock(location_id: int, variant_id: int) -> tuple[int, int]:
    """Зчитати поточні stock_qty і reserved_qty для локації та SKU."""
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


# --- 1. C-03: OUTBOX RELAY (2 SHORT TX, LEASE, NO BREAK, BACKOFF, DLQ, HEARTBEAT) ---


def test_c03_outbox_relay_two_tx_lease_no_break_backoff_and_dlq(
    tmp_path: Path,
) -> None:
    """Outbox Relay не тримає TX під час HTTP, не зупиняється на збої і веде DLQ."""
    # 1. Arrange: створюємо 2 синтетичні події CRM — перша впаде, друга пройде
    bad_event_id = str(uuid.uuid4())
    good_event_id = str(uuid.uuid4())
    event_ids = [bad_event_id, good_event_id]

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO outbox_events (
                id, aggregate_type, aggregate_id, event_type,
                payload_json, status, created_at
            )
            VALUES
                (
                    %s::uuid, 'collection', 990001, 'collection.published',
                    '{"code":"BAD"}'::jsonb, 'pending',
                    NOW() - INTERVAL '10 years'
                ),
                (
                    %s::uuid, 'collection', 990002, 'collection.published',
                    '{"code":"GOOD"}'::jsonb, 'pending',
                    NOW() - INTERVAL '9 years'
                )
            """,
            (bad_event_id, good_event_id),
        )

    lease_verified = False
    second_worker_claimed = -1

    def _dispatch(envelope: dict) -> dict:
        nonlocal lease_verified, second_worker_claimed
        if envelope["event_id"] == bad_event_id:
            # Перевіряємо на окремому з'єднанні, що TX #1 вже закомітила lease
            with get_connection() as conn2, conn2.cursor() as cur2:
                cur2.execute(
                    """
                    SELECT next_retry_at > NOW() AS lease_active
                    FROM outbox_events
                    WHERE id = %s::uuid
                    """,
                    (bad_event_id,),
                )
                lease_verified = bool(cur2.fetchone()["lease_active"])
            # Паралельний воркер має пропустити захоплені події під час lease
            second_stats = crm_outbox_repo.relay_pending_crm_events(
                lambda _env: {"ok": True},
                limit=2,
            )
            second_worker_claimed = second_stats["claimed"]
            raise RuntimeError("CRM 503 temporary timeout")
        return {"ok": True}

    try:
        # 2. Act: запускаємо relay — перша падає, але друга має бути доставлена!
        stats = crm_outbox_repo.relay_pending_crm_events(
            _dispatch,
            limit=2,
            max_attempts=5,
            lease_seconds=60,
        )

        # 3. Assert: TX #1 закомітила lease, здоровий івент published, битий у backoff
        assert lease_verified is True
        assert second_worker_claimed == 0
        assert stats["claimed"] == 2
        assert stats["published"] == 1
        assert stats["failed"] == 1
        assert stats["dead_lettered"] == 0
        assert "CRM 503" in str(stats["last_error"])

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, status, attempts, last_error,
                       published_at IS NOT NULL AS has_published_at,
                       next_retry_at IS NOT NULL AS has_next_retry,
                       next_retry_at > NOW() AS retry_in_future
                FROM outbox_events
                WHERE id = ANY(%s::uuid[])
                """,
                (event_ids,),
            )
            by_id = {row["id"]: row for row in cur.fetchall()}

        assert by_id[good_event_id]["status"] == "published"
        assert by_id[good_event_id]["has_published_at"] is True
        assert by_id[good_event_id]["last_error"] is None
        assert by_id[good_event_id]["has_next_retry"] is False

        assert by_id[bad_event_id]["status"] == "pending"
        assert by_id[bad_event_id]["attempts"] == 1
        assert "CRM 503" in str(by_id[bad_event_id]["last_error"])
        assert by_id[bad_event_id]["retry_in_future"] is True

        # 4. Act & Assert: 5-та невдала спроба переводить подію у DLQ (status='failed')
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                UPDATE outbox_events
                SET attempts = 4, next_retry_at = NOW() - INTERVAL '1 second'
                WHERE id = %s::uuid
                """,
                (bad_event_id,),
            )

        dlq_stats = crm_outbox_repo.relay_pending_crm_events(
            lambda _env: (_ for _ in ()).throw(RuntimeError("Permanent 500")),
            limit=1,
            max_attempts=5,
        )
        assert dlq_stats["failed"] == 1
        assert dlq_stats["dead_lettered"] == 1

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT status, attempts, next_retry_at
                FROM outbox_events
                WHERE id = %s::uuid
                """,
                (bad_event_id,),
            )
            dlq_row = cur.fetchone()
        assert dlq_row["status"] == "failed"
        assert dlq_row["attempts"] == 5
        assert dlq_row["next_retry_at"] is None

        # 5. Перевіряємо запис heartbeat-файлу воркера Outbox Relay
        hb_path = outbox_relay.write_heartbeat(tmp_path / "relay.heartbeat")
        assert hb_path.exists()
        hb_val = float(hb_path.read_text(encoding="utf-8").strip())
        assert hb_val > 1_700_000_000.0
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "DELETE FROM outbox_events WHERE id = ANY(%s::uuid[])",
                (event_ids,),
            )


# --- 2. C-02 & L-02: PRODUCTION GUARDS (SANDBOX PROVIDERS, /pay, /demo/restock) ---


@pytest.mark.parametrize("provider", sorted(SANDBOX_PROVIDERS))
def test_c02_production_rejects_sandbox_checkout_pay_and_restock(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    """У production-середовищі sandbox-чекаут, /pay і /demo/restock повертають 403."""
    # 1. Arrange: логінимо клієнта та адміна і перемикаємо app_env у production
    customer = _login("client@corpusterrae.ua", "corpus2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    prod_settings = replace(app_config.settings, app_env="production")
    monkeypatch.setattr(app_config, "settings", prod_settings)

    try:
        # 2. Act & Assert: чекаут із sandbox-провайдером блокується HTTP 403
        st_chk, _, chk_err = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "provider": provider,
                "payment_method": "online_card",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
            },
        )
        assert st_chk == 403, f"Expected 403 for {provider}, got {st_chk}: {chk_err}"

        # 3. Тестовий /pay і /demo/restock також повертають 403 у production
        st_pay, _, _ = _asgi_request(
            "POST",
            "/api/v1/orders/1/pay",
            headers=cust_headers,
            body={"outcome": "approve"},
        )
        assert st_pay == 403

        st_rst, _, _ = _asgi_request(
            "POST",
            "/api/v1/demo/restock",
            headers=admin_headers,
        )
        assert st_rst == 403
    finally:
        _cleanup_tokens([int(customer["user"]["id"]), int(admin["user"]["id"])])


# --- 3. H-02 & L-02: LATE WEBHOOK ON CANCELLED / EXPIRED + PAYMENT_ROW NONE ---


def test_h02_late_webhook_on_cancelled_and_overdue_pending_triggers_refund(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Пізній invoice.paid після cancel чи таймауту резерву запускає авто-рефанд."""
    # 1. Arrange: створюємо тестового користувача й промокод із max_uses=1
    email = f"h02.race.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    reg_st, _, reg = _asgi_request(
        "POST",
        "/api/v1/auth/register",
        body={"email": email, "password": "password123"},
    )
    assert reg_st == 201
    user_id = int(reg["user"]["id"])
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    loc_id, var_id, _, _ = _find_warehouse_variant()
    stock_before, reserved_before = _get_stock(loc_id, var_id)

    promo_code = f"H02-{uuid.uuid4().hex[:6].upper()}"
    promo_id: int | None = None
    order_ids: list[int] = []
    refund_calls: list[dict] = []

    def _fake_refund(invoice_id: str, *, reason: str) -> dict:
        refund_calls.append({"invoice_id": invoice_id, "reason": reason})
        return {"status": "refunded", "invoice_id": invoice_id}

    monkeypatch.setattr(bank_client, "refund_bank_invoice", _fake_refund)

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO promo_codes (
                    code, discount_type, discount_value, min_order_total,
                    valid_until, is_active, max_uses, used_count
                )
                VALUES (%s, 'fixed', 100.00, 0.00, %s, TRUE, 1, 0)
                RETURNING id
                """,
                (promo_code, datetime.now(UTC) + timedelta(days=5)),
            )
            promo_id = int(cur.fetchone()["id"])

        # 2. Сценарій А: pending замовлення скасовано клієнтом -> приходить invoice.paid
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=headers,
                body={"variant_id": var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 200
        )
        st1, _, ord1_res = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=headers,
            body={
                "provider": "corpus_bank",
                "payment_method": "online_card",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "save_address": False,
                "idempotency_key": f"h02-cancel-{uuid.uuid4().hex[:8]}",
            },
        )
        assert st1 == 201
        order1_id = int(ord1_res["order"]["id"])
        order_ids.append(order1_id)
        inv1_id = str(uuid.uuid4())
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE payments SET provider_payment_id = %s WHERE order_id = %s",
                (inv1_id, order1_id),
            )

        cancel_st, _, _ = _asgi_request(
            "POST", f"/api/v1/orders/{order1_id}/cancel", headers=headers
        )
        assert cancel_st == 200

        raw1 = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order1_id),
                "invoice_id": inv1_id,
                "amount": str(ord1_res["order"]["total"]),
            }
        ).encode("utf-8")
        wh1_st, _, wh1_res = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=raw1,
            headers={"X-Corpus-Bank-Signature": _sign_bank_webhook(raw1)},
        )
        assert wh1_st == 200
        assert wh1_res["skipped_status"] == "cancelled"
        assert wh1_res["refund_needed"] is True
        assert wh1_res["bank_refund_status"] == "succeeded"
        assert len(refund_calls) == 1
        assert refund_calls[0]["invoice_id"] == inv1_id

        # 3. Сценарій Б: pending замовлення з простроченим reserved_until + промокодом
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=headers,
                body={"variant_id": var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 200
        )
        st2, _, ord2_res = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=headers,
            body={
                "promo_code": promo_code,
                "provider": "corpus_bank",
                "payment_method": "online_card",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "save_address": False,
                "idempotency_key": f"h02-exp-{uuid.uuid4().hex[:8]}",
            },
        )
        assert st2 == 201
        order2_id = int(ord2_res["order"]["id"])
        order_ids.append(order2_id)
        inv2_id = str(uuid.uuid4())
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE payments SET provider_payment_id = %s WHERE order_id = %s",
                (inv2_id, order2_id),
            )
            cur.execute(
                """
                UPDATE orders
                SET reserved_until = NOW() - INTERVAL '5 minutes'
                WHERE id = %s
                """,
                (order2_id,),
            )

        raw2 = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order2_id),
                "invoice_id": inv2_id,
                "amount": str(ord2_res["order"]["total"]),
            }
        ).encode("utf-8")
        wh2_st, _, wh2_res = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=raw2,
            headers={"X-Corpus-Bank-Signature": _sign_bank_webhook(raw2)},
        )
        assert wh2_st == 200
        assert wh2_res["skipped_status"] == "expired"
        assert wh2_res["refund_needed"] is True
        assert wh2_res["bank_refund_status"] == "succeeded"
        assert len(refund_calls) == 2

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT status FROM orders WHERE id = %s", (order2_id,))
            assert cur.fetchone()["status"] == "expired"
            cur.execute("SELECT used_count FROM promo_codes WHERE id = %s", (promo_id,))
            assert int(cur.fetchone()["used_count"]) == 0
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM outbox_events
                WHERE event_type = 'payment.late_webhook_refund_needed'
                  AND aggregate_id = ANY(%s)
                """,
                ([order1_id, order2_id],),
            )
            assert int(cur.fetchone()["cnt"]) == 2

        # 4. Сценарій В (L-02): відсутній рядок payments повертає 409 (не 500 TypeError)
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=headers,
                body={"variant_id": var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 200
        )
        st3, _, ord3_res = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=headers,
            body={
                "provider": "corpus_bank",
                "payment_method": "online_card",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "save_address": False,
                "idempotency_key": f"l02-nopay-{uuid.uuid4().hex[:8]}",
            },
        )
        assert st3 == 201
        order3_id = int(ord3_res["order"]["id"])
        order_ids.append(order3_id)
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM payments WHERE order_id = %s", (order3_id,))

        raw3 = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(order3_id),
                "invoice_id": str(uuid.uuid4()),
                "amount": str(ord3_res["order"]["total"]),
            }
        ).encode("utf-8")
        wh3_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-bank",
            body=raw3,
            headers={"X-Corpus-Bank-Signature": _sign_bank_webhook(raw3)},
        )
        assert wh3_st == 409

        # Скасовуємо order3, щоб чисто повернути резерв
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                UPDATE inventory
                SET reserved_qty = GREATEST(0, reserved_qty - 1)
                WHERE location_id = %s AND variant_id = %s
                """,
                (loc_id, var_id),
            )
        assert _get_stock(loc_id, var_id) == (stock_before, reserved_before)
    finally:
        _cleanup_orders(order_ids)
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            if promo_id is not None:
                cur.execute("DELETE FROM promo_codes WHERE id = %s", (promo_id,))
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 4. H-03: CONCURRENT CHECKOUT SERIALIZATION ---


def test_h03_concurrent_checkout_serializes_and_second_gets_400() -> None:
    """Два одночасні чекаути одного кошика серіалізуються: 1 успіх і 1 помилка 400."""
    # 1. Arrange: створюємо ізольованого користувача з 1 товаром у кошику
    email = f"h03.race.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role)
            VALUES (%s, %s, 'Гонка Чекаут', 'customer')
            RETURNING id
            """,
            (email, hash_password("password123")),
        )
        user_id = int(cur.fetchone()["id"])

    loc_id, var_id, _, _ = _find_warehouse_variant(min_free=3)
    stock_before, reserved_before = _get_stock(loc_id, var_id)
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO cart_items (user_id, variant_id, quantity)
            VALUES (%s, %s, 1)
            """,
            (user_id, var_id),
        )

    barrier = threading.Barrier(2)
    successes: list[dict] = []
    errors: list[StoreError] = []
    lock = threading.Lock()

    def _worker(idx: int) -> None:
        barrier.wait()
        try:
            order = order_repo.checkout_order(
                user_id,
                idempotency_key=f"race-{idx}-{uuid.uuid4().hex[:8]}",
                provider="corpus_bank",
                payment_method="online_card",
                fulfillment_type="delivery",
                delivery_city="Київ",
                delivery_branch="Відділення №1",
                save_address=False,
            )
            with lock:
                successes.append(order)
        except StoreError as exc:
            with lock:
                errors.append(exc)

    try:
        # 2. Act: запускаємо 2 потоки одночасно через Barrier(2)
        t1 = threading.Thread(target=_worker, args=(1,))
        t2 = threading.Thread(target=_worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        # 3. Assert: рівно 1 замовлення створено, 2-й потік отримав 400 «Кошик порожній»
        assert len(successes) == 1
        assert len(errors) == 1
        assert errors[0].status_code == 400
        assert "порожній" in errors[0].message.lower()
        assert _get_stock(loc_id, var_id) == (stock_before, reserved_before + 1)
    finally:
        # Знімаємо резерв створеного замовлення і прибираємо тестові дані
        for ord_obj in successes:
            order_repo.cancel_order(user_id, int(ord_obj["id"]))
        _cleanup_orders([int(o["id"]) for o in successes])
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 5. H-04 & L-02: LTV CORRUPTION, MANUAL BANK PAID BLOCK & POS PAYMENT EVENT ---


def test_h04_bank_manual_paid_blocked_mark_paid_once_and_pos_emits_payment() -> None:
    """Блок ручної оплати corpus_bank, точний mark_paid і payment.succeeded POS."""
    # 1. Arrange: логінимо адміна й покупця та знаходимо SKU зі складу
    admin = _login("admin@corpusterrae.ua", "admin2026")
    customer = _login("client@corpusterrae.ua", "corpus2026")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    loc_id, var_id, _, _ = _find_warehouse_variant(min_free=3)
    stock_before, reserved_before = _get_stock(loc_id, var_id)
    order_ids: list[int] = []

    try:
        # 2. Неоплачене corpus_bank замовлення НЕ можна підтвердити вручну (mark_paid)
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=cust_headers,
                body={"variant_id": var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 200
        )
        st_b, _, b_res = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "provider": "corpus_bank",
                "payment_method": "online_card",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "save_address": False,
                "idempotency_key": f"h04-bank-{uuid.uuid4().hex[:8]}",
            },
        )
        assert st_b == 201
        bank_order_id = int(b_res["order"]["id"])
        order_ids.append(bank_order_id)

        st_bypass, _, _ = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{bank_order_id}/status",
            headers=admin_headers,
            body={"status": "packing", "mark_paid": True},
        )
        assert st_bypass == 409

        # 3. Оплачуємо через підписаний вебхук, потім mark_paid=True має емітити False!
        inv_id = str(uuid.uuid4())
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE payments SET provider_payment_id = %s WHERE order_id = %s",
                (inv_id, bank_order_id),
            )
        raw_paid = json.dumps(
            {
                "event_type": "invoice.paid",
                "external_order_id": str(bank_order_id),
                "invoice_id": inv_id,
                "amount": str(b_res["order"]["total"]),
            }
        ).encode("utf-8")
        assert (
            _asgi_request(
                "POST",
                "/api/v1/webhooks/corpus-bank",
                body=raw_paid,
                headers={"X-Corpus-Bank-Signature": _sign_bank_webhook(raw_paid)},
            )[0]
            == 200
        )

        st_pack, _, _ = _asgi_request(
            "PATCH",
            f"/api/v1/admin/orders/{bank_order_id}/status",
            headers=admin_headers,
            body={"status": "packing", "mark_paid": True},
        )
        assert st_pack == 200
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT payload_json
                FROM outbox_events
                WHERE event_type = 'order.status_updated' AND aggregate_id = %s
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (bank_order_id,),
            )
            ev_payload = cur.fetchone()["payload_json"]
        assert ev_payload["mark_paid"] is False

        # 4. Оплачений POS-продаж емітить І order.pos_created, І payment.succeeded
        st_pos, _, pos_res = _asgi_request(
            "POST",
            "/api/v1/admin/orders",
            headers=admin_headers,
            body={
                "customer_email": "client@corpusterrae.ua",
                "fulfillment_type": "delivery",
                "carrier": "NovaPoshta",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "payment_method": "pos_terminal",
                "channel": "pos",
                "items": [{"variant_id": var_id, "quantity": 1}],
            },
        )
        assert st_pos == 201, pos_res
        pos_order_id = int(pos_res["order"]["id"])
        order_ids.append(pos_order_id)

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT event_type, payload_json
                FROM outbox_events
                WHERE payload_json ->> 'order_id' = %s
                """,
                (str(pos_order_id),),
            )
            pos_events = {
                row["event_type"]: row["payload_json"] for row in cur.fetchall()
            }

        assert "order.pos_created" in pos_events
        assert "payment.succeeded" in pos_events
        pay_ev = pos_events["payment.succeeded"]
        assert int(pay_ev["order_id"]) == pos_order_id
        assert Decimal(str(pay_ev["amount"])) == Decimal(str(pos_res["order"]["total"]))
        assert pay_ev["provider"] == "pos_terminal"
        assert pay_ev["channel"] == "pos"

        # Відновлюємо списаний залишок перед видаленням тестових замовлень
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                UPDATE inventory
                SET stock_qty = stock_qty + 2
                WHERE location_id = %s AND variant_id = %s
                """,
                (loc_id, var_id),
            )
        assert _get_stock(loc_id, var_id) == (stock_before, reserved_before)
    finally:
        _cleanup_orders(order_ids)
        _cleanup_tokens([int(admin["user"]["id"]), int(customer["user"]["id"])])


# --- 6. H-07: MERCHANDISER LIVE GUARD, pv.is_active ENFORCEMENT & MANAGER PII ---


def test_h07_merchandiser_live_guard_variant_is_active_and_manager_pii_scope() -> None:
    """Мерчендайзер не чіпає live, pv.is_active діє скрізь, менеджер — свій PII."""
    # 1. Arrange: авторизуємо merchandiser, admin, manager Львова та покупця
    merch = _login("studio.merchandiser@corpusterrae.ua", "studio2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    lviv_mgr = _login("lviv.manager@corpusterrae.ua", "manager2026")
    customer = _login("client@corpusterrae.ua", "corpus2026")

    merch_headers = {"Authorization": f"Bearer {merch['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    lviv_headers = {"Authorization": f"Bearer {lviv_mgr['access_token']}"}
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}

    loc_id, pub_var_id, pub_slug, pub_prod_id = _find_warehouse_variant(min_free=2)
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT lb.id, lb.collection_id
            FROM lookbooks lb
            JOIN collections c ON c.id = lb.collection_id
            WHERE c.status = 'published'
            ORDER BY lb.id
            LIMIT 1
            """
        )
        pub_lb = cur.fetchone()
        pub_lb_id = int(pub_lb["id"])
        pub_col_id = int(pub_lb["collection_id"])
        cur.execute(
            "SELECT id, code FROM locations WHERE code IN ('ST-KYIV', 'ST-LVIV')"
        )
        loc_by_code = {r["code"]: int(r["id"]) for r in cur.fetchall()}

    order_ids: list[int] = []
    temp_user_ids: list[int] = []

    try:
        # 2. Merchandiser отримує 403 на зміну ціни, полів live-товару й live-Lookbook
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/variants/{pub_var_id}",
                headers=merch_headers,
                body={"price": "1.00"},
            )[0]
            == 403
        )
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/products/{pub_prod_id}",
                headers=merch_headers,
                body={"name": "Неавторизована зміна"},
            )[0]
            == 403
        )
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/studio/lookbooks/{pub_lb_id}",
                headers=merch_headers,
                body={"is_active": False},
            )[0]
            == 403
        )
        assert (
            _asgi_request(
                "POST",
                "/api/v1/studio/lookbooks",
                headers=merch_headers,
                body={
                    "collection_id": pub_col_id,
                    "code": f"H07-{uuid.uuid4().hex[:6]}",
                    "title": "Заборонений Live Lookbook",
                    "image_url": "/static/assets/images/ct-terroni-shell.png",
                },
            )[0]
            == 403
        )

        # 3. Адмін деактивує SKU (is_active=False) -> ховається з каталогу, кошика, POS
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=cust_headers,
                body={"variant_id": pub_var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 200
        )

        deact_st, _, deact_data = _asgi_request(
            "PATCH",
            f"/api/v1/studio/variants/{pub_var_id}",
            headers=admin_headers,
            body={"is_active": False},
        )
        assert deact_st == 200
        assert deact_data["variant"]["is_active"] is False

        # У публічному PDP деактивований SKU відсутній
        pdp_st, _, pdp = _asgi_request("GET", f"/api/v1/products/{pub_slug}")
        assert pdp_st == 200
        assert all(v["id"] != pub_var_id for v in pdp["product"]["variants"])

        # Додати деактивований SKU в кошик неможливо (404)
        assert (
            _asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers=cust_headers,
                body={"variant_id": pub_var_id, "quantity": 1, "mode": "set"},
            )[0]
            == 404
        )

        # Оформити замовлення з раніше доданим деактивованим SKU неможливо (400)
        chk_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/orders",
            headers=cust_headers,
            body={
                "fulfillment_type": "delivery",
                "payment_method": "online_card",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "save_address": False,
            },
        )
        assert chk_st == 400

        # Продати деактивований SKU через POS неможливо (400)
        pos_st, _, _ = _asgi_request(
            "POST",
            "/api/v1/admin/orders",
            headers=admin_headers,
            body={
                "customer_email": "client@corpusterrae.ua",
                "fulfillment_type": "delivery",
                "delivery_city": "Київ",
                "delivery_branch": "Відділення №1",
                "payment_method": "pos_terminal",
                "items": [{"variant_id": pub_var_id, "quantity": 1}],
            },
        )
        assert pos_st == 400

        # Повертаємо SKU у стан is_active=True
        react_st, _, react_data = _asgi_request(
            "PATCH",
            f"/api/v1/studio/variants/{pub_var_id}",
            headers=admin_headers,
            body={"is_active": True},
        )
        assert react_st == 200
        assert react_data["variant"]["is_active"] is True

        # 4. Manager PII Scope: менеджер Львова бачить лише клієнтів ST-LVIV
        tag = uuid.uuid4().hex[:8]
        lviv_email = f"pii.lviv.{tag}@corpusterrae.ua"
        kyiv_email = f"pii.kyiv.{tag}@corpusterrae.ua"
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            for em, loc_target in (
                (lviv_email, loc_by_code["ST-LVIV"]),
                (kyiv_email, loc_by_code["ST-KYIV"]),
            ):
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, full_name, role)
                    VALUES (%s, %s, %s, 'customer')
                    RETURNING id
                    """,
                    (em, hash_password("password123"), f"Клієнт {tag}"),
                )
                uid = int(cur.fetchone()["id"])
                temp_user_ids.append(uid)
                cur.execute(
                    """
                    INSERT INTO orders (
                        user_id, fulfillment_location_id, channel, status,
                        subtotal, discount_amount, delivery_cost, total,
                        idempotency_key
                    )
                    VALUES (
                        %s, %s, 'pos', 'paid',
                        1000.00, 0.00, 0.00, 1000.00, %s
                    )
                    RETURNING id
                    """,
                    (uid, loc_target, f"pii-{tag}-{loc_target}"),
                )
                order_ids.append(int(cur.fetchone()["id"]))

        mgr_st, _, mgr_custs = _asgi_request(
            "GET", f"/api/v1/admin/customers?q={tag}", headers=lviv_headers
        )
        assert mgr_st == 200
        mgr_emails = {c["email"] for c in mgr_custs["customers"]}
        assert lviv_email in mgr_emails
        assert kyiv_email not in mgr_emails

        adm_st, _, adm_custs = _asgi_request(
            "GET", f"/api/v1/admin/customers?q={tag}", headers=admin_headers
        )
        assert adm_st == 200
        adm_emails = {c["email"] for c in adm_custs["customers"]}
        assert {lviv_email, kyiv_email} <= adm_emails
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE product_variants SET is_active = TRUE WHERE id = %s",
                (pub_var_id,),
            )
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND variant_id = %s",
                (int(customer["user"]["id"]), pub_var_id),
            )
        _cleanup_orders(order_ids)
        if temp_user_ids:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = ANY(%s)", (temp_user_ids,))
        _cleanup_tokens(
            [
                int(merch["user"]["id"]),
                int(admin["user"]["id"]),
                int(lviv_mgr["user"]["id"]),
                int(customer["user"]["id"]),
            ]
        )


# --- 7. M-01: PROMO EXHAUSTION DOS FIX & VALIDATION METADATA LEAK ---


def test_m01_promo_usage_released_on_cancel_expire_and_no_invalid_leak() -> None:
    """Скасування/прострочення pending повертає used_count; невалідне промо не тече."""
    # 1. Arrange: створюємо тестовий промокод із max_uses=1 та порогом 50000 грн
    customer = _login("client@corpusterrae.ua", "corpus2026")
    admin = _login("admin@corpusterrae.ua", "admin2026")
    cust_headers = {"Authorization": f"Bearer {customer['access_token']}"}
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    _, var_id, _, _ = _find_warehouse_variant(min_free=2)

    promo_code = f"M01-{uuid.uuid4().hex[:6].upper()}"
    secret_promo_code = f"M01SEC-{uuid.uuid4().hex[:6].upper()}"
    promo_ids: list[int] = []
    order_ids: list[int] = []

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO promo_codes (
                    code, discount_type, discount_value, min_order_total,
                    valid_until, is_active, max_uses, used_count
                )
                VALUES
                    (%s, 'fixed', 200.00, 0.00, %s, TRUE, 1, 0),
                    (%s, 'percent', 45.00, 50000.00, %s, FALSE, 10, 0)
                RETURNING id
                """,
                (
                    promo_code,
                    datetime.now(UTC) + timedelta(days=5),
                    secret_promo_code,
                    datetime.now(UTC) + timedelta(days=5),
                ),
            )
            promo_ids = [int(r["id"]) for r in cur.fetchall()]
        active_promo_id = promo_ids[0]

        # 2. Невалідна валідація НЕ витікає discount_type/discount_value/min_order_total
        val_st, _, val_data = _asgi_request(
            "POST",
            "/api/v1/cart/validate-promo",
            body={"code": secret_promo_code, "subtotal": "1000.00"},
        )
        assert val_st == 200
        assert val_data["valid"] is False
        assert val_data["discount_amount"] == 0.0
        assert val_data.get("discount_type") is None
        assert val_data.get("discount_value") is None
        assert val_data.get("min_order_total") is None
        assert "discount_type" not in val_data
        assert "discount_value" not in val_data
        assert "min_order_total" not in val_data

        def _checkout_with_promo(tag: str) -> int:
            assert (
                _asgi_request(
                    "POST",
                    "/api/v1/cart/items",
                    headers=cust_headers,
                    body={"variant_id": var_id, "quantity": 1, "mode": "set"},
                )[0]
                == 200
            )
            st, _, data = _asgi_request(
                "POST",
                "/api/v1/orders",
                headers=cust_headers,
                body={
                    "promo_code": promo_code,
                    "fulfillment_type": "delivery",
                    "payment_method": "online_card",
                    "delivery_city": "Київ",
                    "delivery_branch": "Відділення №1",
                    "save_address": False,
                    "idempotency_key": f"m01-{tag}-{uuid.uuid4().hex[:8]}",
                },
            )
            assert st == 201, data
            oid = int(data["order"]["id"])
            order_ids.append(oid)
            return oid

        def _promo_used() -> int:
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT used_count FROM promo_codes WHERE id = %s",
                    (active_promo_id,),
                )
                return int(cur.fetchone()["used_count"])

        # 3. Скасування pending покупцем повертає used_count з 1 назад у 0
        oid1 = _checkout_with_promo("cust-cancel")
        assert _promo_used() == 1
        assert (
            _asgi_request(
                "POST", f"/api/v1/orders/{oid1}/cancel", headers=cust_headers
            )[0]
            == 200
        )
        assert _promo_used() == 0

        # 4. Скасування pending адміном повертає used_count з 1 назад у 0
        oid2 = _checkout_with_promo("adm-cancel")
        assert _promo_used() == 1
        assert (
            _asgi_request(
                "PATCH",
                f"/api/v1/admin/orders/{oid2}/status",
                headers=admin_headers,
                body={"status": "cancelled"},
            )[0]
            == 200
        )
        assert _promo_used() == 0

        # 5. Прострочення pending (release_expired_reservations) повертає used_count у 0
        oid3 = _checkout_with_promo("expire")
        assert _promo_used() == 1
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                UPDATE orders
                SET reserved_until = NOW() - INTERVAL '3 minutes'
                WHERE id = %s
                """,
                (oid3,),
            )
        assert order_repo.release_expired_reservations() >= 1
        assert _promo_used() == 0
    finally:
        _cleanup_orders(order_ids)
        if promo_ids:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM promo_codes WHERE id = ANY(%s)", (promo_ids,))
        _cleanup_tokens([int(customer["user"]["id"]), int(admin["user"]["id"])])


# --- 8. H-05: RECONCILIATION WINDOW & FALSY 0.0 CHECKSUM IN ADMIN.JS ---


def test_h05_reconciliation_aligns_window_and_admin_js_handles_zero_checksum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Звірка обмежується вікном 25 інвойсів банку; admin.js показує checksum 0.0."""
    # 1. Arrange: імітуємо 25 свіжих інвойсів у банку і 1 старіший поза вікном
    captured_limits: list[int] = []
    now = datetime.now(UTC)

    bank_invoices = [
        {
            "invoice_id": f"inv-{i}",
            "status": "paid",
            "amount": 1000.0,
            "created_at": (now - timedelta(minutes=i)).isoformat(),
        }
        for i in range(25)
    ]

    def _fake_store_payments(limit: int = 50) -> list[dict]:
        captured_limits.append(limit)
        rows = [
            {
                "payment_id": i + 1,
                "order_id": 500 + i,
                "order_status": "paid",
                "order_total": 1000.0,
                "payment_status": "succeeded",
                "provider_payment_id": f"inv-{i}",
                "payment_amount": 1000.0,
                "customer_email": "client@corpusterrae.ua",
                "created_at": (now - timedelta(minutes=i)).isoformat(),
            }
            for i in range(24)
        ]
        # Додаємо 25-й платіж старший за вікно банку — він не має давати false-positive
        rows.append(
            {
                "payment_id": 999,
                "order_id": 499,
                "order_status": "paid",
                "order_total": 1000.0,
                "payment_status": "succeeded",
                "provider_payment_id": "inv-older-than-window",
                "payment_amount": 1000.0,
                "customer_email": "client@corpusterrae.ua",
                "created_at": (now - timedelta(hours=5)).isoformat(),
            }
        )
        return rows[:limit]

    monkeypatch.setattr(admin_repo, "get_store_bank_payments", _fake_store_payments)
    monkeypatch.setattr(admin_repo, "list_pending_refund_outbox", lambda: [])
    monkeypatch.setattr(
        bank_client,
        "fetch_bank_dashboard",
        lambda: {"invoices": bank_invoices, "ledger_checksum": 0.0},
    )

    # 2. Act: запускаємо звірку платежів
    result = admin_service.get_bank_reconciliation()

    # 3. Assert: запитано limit=25, жодного хибного missing_in_bank, checksum = 0.0
    assert captured_limits == [25]
    assert result["bank_online"] is True
    assert result["ledger_checksum"] == 0.0
    assert result["checked_count"] == 24
    assert result["mismatches"] == []

    # 4. Перевіряємо admin.js на відсутність falsy-перевірки `data.ledger_checksum ?`
    admin_js_path = Path(__file__).resolve().parents[2] / "src/static/js/admin.js"
    admin_js = admin_js_path.read_text(encoding="utf-8")
    assert 'data.ledger_checksum != null && data.ledger_checksum !== ""' in admin_js
    assert ".innerHTML" not in admin_js


# --- 9. C-05: PRODUCTION SEED SAFETY ---


def test_c05_production_seed_skips_dev_passwords_and_preserves_customer_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """У production init_db не сідить dev-паролі й не перезаписує customer_tier."""
    # 1. Arrange: готуємо 2 тимчасові тестові записи без втручання у живі акаунти
    suffix = uuid.uuid4().hex[:8]
    prod_skip_email = f"c05.prod.skip.{suffix}@corpusterrae.ua"
    tier_keep_email = f"c05.tier.keep.{suffix}@corpusterrae.ua"
    created_ids: list[int] = []

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role, customer_tier)
            VALUES (%s, %s, 'ВІП Збереження', 'customer', 'vip')
            RETURNING id
            """,
            (tier_keep_email, hash_password("strong-pass-123")),
        )
        created_ids.append(int(cur.fetchone()["id"]))

    fake_seed_users = [
        (
            prod_skip_email,
            "admin2026",
            "Тест",
            "Адмін",
            None,
            "+380670000001",
            "admin",
            "vip",
            None,
        ),
        (
            tier_keep_email,
            "manager2026",
            "Тест",
            "Клієнт",
            None,
            "+380670000002",
            "customer",
            "standard",
            None,
        ),
    ]
    monkeypatch.setattr(db_seed, "SEED_STAFF_AND_DEMO_USERS", fake_seed_users)

    try:
        # 2. Act: запускаємо init_db() у production-режимі
        monkeypatch.setenv("APP_ENV", "production")
        db_seed.init_db()

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM users WHERE LOWER(email) = %s",
                (prod_skip_email,),
            )
            assert cur.fetchone() is None
            cur.execute(
                "SELECT customer_tier FROM users WHERE LOWER(email) = %s",
                (tier_keep_email,),
            )
            assert cur.fetchone()["customer_tier"] == "vip"

        # 3. У development-режимі існуючий customer_tier також не затирається
        monkeypatch.setenv("APP_ENV", "development")
        db_seed.init_db()

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM users WHERE LOWER(email) = %s",
                (prod_skip_email,),
            )
            inserted_dev = cur.fetchone()
            assert inserted_dev is not None
            created_ids.append(int(inserted_dev["id"]))
            cur.execute(
                "SELECT customer_tier FROM users WHERE LOWER(email) = %s",
                (tier_keep_email,),
            )
            assert cur.fetchone()["customer_tier"] == "vip"
    finally:
        if created_ids:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = ANY(%s)", (created_ids,))
