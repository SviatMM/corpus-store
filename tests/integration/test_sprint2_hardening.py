"""Регресійні тести Sprint 2: PBKDF2-600k, JTI/Cookie, Reuse, Bank/CRM HMAC, гонки."""

import hashlib
import io
import json
import secrets
import threading
import time
import uuid
from dataclasses import replace
from decimal import Decimal

import pytest

from api import create_app
from conftest import asgi_request, make_bank_webhook_headers
from core import config as app_config
from core.exceptions import StoreError
from core.security import (
    _LEGACY_PBKDF2_ITERATIONS,
    hash_password,
    needs_rehash,
    verify_password,
)
from db.connection import _build_conn_kwargs, _LifoConnectionPool, get_connection
from services import bank_client, outbox_relay
from services.crm_client import sign_crm_payload


def _extract_cookie_value(set_cookie_header: str, cookie_name: str) -> str | None:
    """Дістати значення cookie за назвою із заголовка Set-Cookie."""
    prefix = f"{cookie_name}="
    for line in set_cookie_header.splitlines():
        first_part = line.split(";", 1)[0].strip()
        if first_part.startswith(prefix):
            return first_part.removeprefix(prefix)
    return None


def _make_legacy_100k_hash(password: str) -> str:
    """Сформувати legacy PBKDF2-хеш (100 000 ітерацій, формат salt$digest)."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _LEGACY_PBKDF2_ITERATIONS,
    ).hex()
    return f"{salt}${digest}"


# --- 1. PBKDF2 600K + LEGACY BACKWARD COMPAT + TRANSPARENT REHASH ---


def test_h06_pbkdf2_600k_legacy_compat_and_transparent_rehash_on_login() -> None:
    """Legacy 100k-хеш (навіть 6 симв.) входить і прозоро оновлюється до 600k."""
    # 1. Arrange: створюємо ізольованого юзера зі старим 100k-хешем пароля з 6 символів
    email = f"legacy.rehash.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    legacy_pass = "old6ch"
    legacy_hash = _make_legacy_100k_hash(legacy_pass)
    assert needs_rehash(legacy_hash) is True
    assert verify_password(legacy_pass, legacy_hash) is True

    user_id: int | None = None
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, password_hash, full_name, role)
                VALUES (%s, %s, 'Тест Рехеш', 'customer')
                RETURNING id
                """,
                (email, legacy_hash),
            )
            user_id = int(cur.fetchone()["id"])

        # 2. Act: входимо зі старим паролем — логін має пройти й оновити хеш у БД
        st_login, _, login_data = asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": email, "password": legacy_pass},
        )
        assert st_login == 200
        assert isinstance(login_data, dict)
        assert login_data["access_token"]

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (user_id,))
            upgraded_hash = str(cur.fetchone()["password_hash"])

        # 3. Assert: хеш оновлено до pbkdf2_sha256$600000$, повторний логін працює
        assert upgraded_hash.startswith("pbkdf2_sha256$600000$")
        assert needs_rehash(upgraded_hash) is False
        assert verify_password(legacy_pass, upgraded_hash) is True

        st_again, _, _ = asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": email, "password": legacy_pass},
        )
        assert st_again == 200

        # 4. Реєстрація з паролем < 8 символів відхиляється 422
        st_short, _, _ = asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={
                "email": f"short.{uuid.uuid4().hex[:8]}@corpusterrae.ua",
                "password": "short77",
            },
        )
        assert st_short == 422
    finally:
        if user_id is not None:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 2. REFRESH TOKEN REUSE DETECTION (REVOKE ALL SESSIONS) ---


def test_h06_refresh_token_reuse_revokes_all_active_sessions() -> None:
    """Повторне використання ротованого Refresh-токена відкликає ВСІ сесії юзера."""
    # 1. Arrange: реєструємо ізольованого користувача і створюємо 2 сесії (Device A & B)
    email = f"reuse.guard.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    password = "StrongPassword2026"
    user_id: int | None = None
    try:
        st_reg, _, reg_data = asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={"email": email, "password": password},
        )
        assert st_reg == 201
        assert isinstance(reg_data, dict)
        user_id = int(reg_data["user"]["id"])
        device_a_r1 = str(reg_data["refresh_token"])

        st_b, _, login_b = asgi_request(
            "POST",
            "/api/v1/auth/login",
            body={"email": email, "password": password},
        )
        assert st_b == 200
        assert isinstance(login_b, dict)
        device_b_r1 = str(login_b["refresh_token"])

        # 2. Легітимна ротація Device A: device_a_r1 → device_a_r2
        st_rot, _, rot_data = asgi_request(
            "POST",
            "/api/v1/auth/refresh",
            body={"refresh_token": device_a_r1},
        )
        assert st_rot == 200
        assert isinstance(rot_data, dict)
        device_a_r2 = str(rot_data["refresh_token"])

        # 3. Act: зловмисник повторно надсилає вже відкликаний device_a_r1
        st_reuse, _, _ = asgi_request(
            "POST",
            "/api/v1/auth/refresh",
            body={"refresh_token": device_a_r1},
        )
        assert st_reuse == 401

        # 4. Assert: УСІ refresh-токени цього користувача в БД відкликано
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS active_cnt
                FROM refresh_tokens
                WHERE user_id = %s AND revoked_at IS NULL
                """,
                (user_id,),
            )
            assert int(cur.fetchone()["active_cnt"]) == 0

        # Обидві активні раніше сесії (Device A2 і Device B1) тепер повертають 401
        assert (
            asgi_request(
                "POST",
                "/api/v1/auth/refresh",
                body={"refresh_token": device_a_r2},
            )[0]
            == 401
        )
        assert (
            asgi_request(
                "POST",
                "/api/v1/auth/refresh",
                body={"refresh_token": device_b_r1},
            )[0]
            == 401
        )
    finally:
        if user_id is not None:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 3. JTI REVOCATION ON LOGOUT + HTTPONLY REFRESH COOKIE ROUNDTRIP ---


def test_h06_logout_revokes_jti_immediately_and_httponly_cookie_roundtrip() -> None:
    """Logout негайно блокує access JWT за JTI (401) і очищує HttpOnly cookie."""
    # 1. Arrange: реєструємо покупця і перевіряємо Set-Cookie з HttpOnly + SameSite=lax
    email = f"jti.cookie.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    user_id: int | None = None
    try:
        st_reg, reg_headers, reg_data = asgi_request(
            "POST",
            "/api/v1/auth/register",
            body={"email": email, "password": "StrongPassword2026"},
        )
        assert st_reg == 201
        assert isinstance(reg_data, dict)
        user_id = int(reg_data["user"]["id"])

        set_cookie_1 = reg_headers.get("set-cookie", "")
        assert "corpus_refresh_token=" in set_cookie_1
        assert "httponly" in set_cookie_1.lower()
        assert "path=/api/v1/auth" in set_cookie_1.lower()
        assert "samesite=lax" in set_cookie_1.lower()
        cookie_r1 = _extract_cookie_value(set_cookie_1, "corpus_refresh_token")
        assert cookie_r1 == reg_data["refresh_token"]

        # 2. Ротуємо сесію виключно через HttpOnly cookie (без JSON-тіла)
        st_ref, ref_headers, ref_data = asgi_request(
            "POST",
            "/api/v1/auth/refresh",
            headers={"Cookie": f"corpus_refresh_token={cookie_r1}"},
        )
        assert st_ref == 200
        assert isinstance(ref_data, dict)
        access_2 = str(ref_data["access_token"])
        cookie_r2 = _extract_cookie_value(
            ref_headers.get("set-cookie", ""), "corpus_refresh_token"
        )
        assert cookie_r2 == ref_data["refresh_token"]
        assert cookie_r2 != cookie_r1

        # До logout новий access JWT працює (200)
        assert (
            asgi_request(
                "GET",
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {access_2}"},
            )[0]
            == 200
        )

        # 3. Act: logout із Bearer JWT + cookie (без JSON-тіла)
        st_out, out_headers, out_data = asgi_request(
            "POST",
            "/api/v1/auth/logout",
            headers={
                "Authorization": f"Bearer {access_2}",
                "Cookie": f"corpus_refresh_token={cookie_r2}",
            },
        )
        assert st_out == 200
        assert isinstance(out_data, dict)
        assert out_data["refresh_revoked"] is True
        assert out_data["access_revoked"] is True
        cleared_cookie = out_headers.get("set-cookie", "").lower()
        assert "corpus_refresh_token=" in cleared_cookie
        assert "max-age=0" in cleared_cookie

        # 4. Assert: той самий access JWT негайно повертає 401 (JTI відкликано)
        st_after, _, _ = asgi_request(
            "GET",
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {access_2}"},
        )
        assert st_after == 401
    finally:
        if user_id is not None:
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 4. BANK TIMESTAMP-HMAC + X-MERCHANT-KEY ON RECONCILIATION ---


def test_c01_c04_bank_webhook_timestamp_hmac_and_dashboard_merchant_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Вебхук банку блокує погані ts, а fetch_bank_dashboard шле X-Merchant-Key."""
    # 1. Перевіряємо HTTP-маршрут /api/v1/webhooks/corpus-bank на невалідні timestamp
    raw_body = json.dumps(
        {
            "event_type": "invoice.paid",
            "external_order_id": "999999999",
            "invoice_id": str(uuid.uuid4()),
            "amount": "100.00",
        }
    ).encode("utf-8")

    # 1a. Без заголовка X-Corpus-Bank-Timestamp -> 401
    valid_headers = make_bank_webhook_headers(raw_body)
    st_no_ts, _, _ = asgi_request(
        "POST",
        "/api/v1/webhooks/corpus-bank",
        body=raw_body,
        headers={"X-Corpus-Bank-Signature": valid_headers["X-Corpus-Bank-Signature"]},
    )
    assert st_no_ts == 401

    # 1b. Прострочений timestamp (-305 с) -> 401
    expired_headers = make_bank_webhook_headers(
        raw_body, timestamp=str(int(time.time()) - 305)
    )
    st_exp, _, _ = asgi_request(
        "POST",
        "/api/v1/webhooks/corpus-bank",
        body=raw_body,
        headers=expired_headers,
    )
    assert st_exp == 401

    # 1c. Підмінений timestamp (+1 с від підписаного) -> 401
    tampered_headers = {
        "X-Corpus-Bank-Timestamp": str(
            int(valid_headers["X-Corpus-Bank-Timestamp"]) + 1
        ),
        "X-Corpus-Bank-Signature": valid_headers["X-Corpus-Bank-Signature"],
    }
    st_tamp, _, _ = asgi_request(
        "POST",
        "/api/v1/webhooks/corpus-bank",
        body=raw_body,
        headers=tampered_headers,
    )
    assert st_tamp == 401

    # 1d. Валідний Timestamp-HMAC проходить криптоперевірку і доходить до пошуку (404)
    st_valid, _, _ = asgi_request(
        "POST",
        "/api/v1/webhooks/corpus-bank",
        body=raw_body,
        headers=valid_headers,
    )
    assert st_valid == 404

    # 2. Перевіряємо, що fetch_bank_dashboard() завжди передає X-Merchant-Key
    captured_headers: dict[str, str] = {}

    class _DummyResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

    class _DummyOpener:
        def open(self, req, timeout: int = 5):
            assert timeout == 5
            captured_headers.update(dict(req.header_items()))
            return _DummyResponse(b'{"invoices":[],"ledger_checksum":"ok"}')

    monkeypatch.setattr(
        bank_client.urllib.request,
        "build_opener",
        lambda *_args, **_kwargs: _DummyOpener(),
    )
    dash = bank_client.fetch_bank_dashboard()
    assert dash["ledger_checksum"] == "ok"
    assert (
        captured_headers.get("X-merchant-key") == app_config.settings.bank_merchant_key
    )


# --- 5. CRM WEBHOOK EVENT_ID REPLAY DEDUPLICATION ---


def test_m06_crm_webhook_event_id_dedup_is_true_noop() -> None:
    """Повторний CRM-вебхук із тим самим event_id у межах 300с не мутує users."""
    # 1. Arrange: створюємо ізольованого покупця (standard) і фіксований event_id
    email = f"crm.dedup.{uuid.uuid4().hex[:8]}@corpusterrae.ua"
    event_id = f"sprint2-crm-dedup-{uuid.uuid4().hex[:12]}"
    user_id: int | None = None
    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (email, password_hash, full_name, role, customer_tier)
                VALUES (%s, %s, 'Дедуп Клієнт', 'customer', 'standard')
                RETURNING id
                """,
                (email, hash_password("StrongPass2026")),
            )
            user_id = int(cur.fetchone()["id"])

        payload = json.dumps(
            {
                "event_id": event_id,
                "event_type": "customer.vip_upgraded",
                "external_user_id": user_id,
                "tier": "vip",
            }
        ).encode("utf-8")

        # 2. Перша доставка підвищує клієнта до vip і записує event_id у БД
        ts1 = str(int(time.time()))
        st1, _, d1 = asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            body=payload,
            headers={
                "X-Corpus-Crm-Timestamp": ts1,
                "X-Corpus-Crm-Signature": sign_crm_payload(payload, ts1),
            },
        )
        assert st1 == 200
        assert isinstance(d1, dict)
        assert d1["upgraded"] is True
        assert d1["duplicate"] is False

        # 3. Вручну повертаємо статус на standard і повторюємо той самий event_id
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET customer_tier = 'standard' WHERE id = %s",
                (user_id,),
            )

        ts2 = str(int(time.time()))
        st2, _, d2 = asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            body=payload,
            headers={
                "X-Corpus-Crm-Timestamp": ts2,
                "X-Corpus-Crm-Signature": sign_crm_payload(payload, ts2),
            },
        )
        assert st2 == 200
        assert isinstance(d2, dict)
        assert d2["duplicate"] is True
        assert d2["upgraded"] is False

        # 4. Assert: дедуплікація залишила користувача у статусі standard
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT customer_tier FROM users WHERE id = %s", (user_id,))
            assert cur.fetchone()["customer_tier"] == "standard"
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "DELETE FROM webhook_processed_events WHERE event_id = %s",
                (event_id,),
            )
            if user_id is not None:
                cur.execute("DELETE FROM users WHERE id = %s", (user_id,))


# --- 6. AUTOMATED BANK REFUND RETRY WORKER (2-TX LEASE + DLQ BACKOFF) ---


def test_h05_automated_refund_retry_worker_success_and_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Воркер ретраїв рефанду ставить lease у TX #1, виконує HTTP поза TX і веде DLQ."""
    # 1. Arrange: вставляємо 2 ізольовані події рефанду (успішна + постійний збій)
    ok_event_id = str(uuid.uuid4())
    fail_event_id = str(uuid.uuid4())
    ok_invoice = f"inv-ok-{uuid.uuid4().hex[:8]}"
    fail_invoice = f"inv-fail-{uuid.uuid4().hex[:8]}"

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO outbox_events (
                    id, aggregate_type, aggregate_id, event_type, payload_json, status
                )
                VALUES
                    (
                        %s::uuid, 'order', 900001,
                        'payment.refund_retry_required', %s::jsonb, 'pending'
                    ),
                    (
                        %s::uuid, 'order', 900002,
                        'payment.late_webhook_refund_needed', %s::jsonb, 'pending'
                    )
                """,
                (
                    ok_event_id,
                    json.dumps(
                        {
                            "order_id": 900001,
                            "invoice_id": ok_invoice,
                            "reason": "Автоповернення (тест успіху)",
                        }
                    ),
                    fail_event_id,
                    json.dumps(
                        {
                            "order_id": 900002,
                            "invoice_id": fail_invoice,
                            "reason": "Автоповернення (тест DLQ)",
                        }
                    ),
                ),
            )

        # 2. CRM relay НІКОЛИ не чіпає події банківського рефанду
        crm_calls: list[dict] = []
        monkeypatch.setattr(
            outbox_relay.crm_client,
            "dispatch_outbox_event",
            lambda env: crm_calls.append(env) or {"ok": True},
        )
        outbox_relay.relay_once(limit=50)
        assert not any(
            c.get("event_id") in (ok_event_id, fail_event_id) for c in crm_calls
        )

        # 3. Act: запускаємо process_pending_refund_retries із перевіркою lease
        observed_lease: dict[str, bool] = {}

        def _fake_refund(*, invoice_id: str, reason: str) -> dict:
            assert reason
            with get_connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT next_retry_at > NOW() AS has_lease
                    FROM outbox_events
                    WHERE id = %s::uuid
                    """,
                    (ok_event_id if invoice_id == ok_invoice else fail_event_id,),
                )
                observed_lease[invoice_id] = bool(cur.fetchone()["has_lease"])
            if invoice_id == fail_invoice:
                raise StoreError("CORPUS BANK 503", status_code=503)
            return {"status": "refunded", "invoice_id": invoice_id}

        monkeypatch.setattr(bank_client, "refund_bank_invoice", _fake_refund)

        res1 = outbox_relay.process_pending_refund_retries(limit=20, max_attempts=3)
        assert res1["published"] >= 1
        assert res1["failed"] >= 1
        assert observed_lease.get(ok_invoice) is True
        assert observed_lease.get(fail_invoice) is True

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT status, published_at FROM outbox_events WHERE id = %s::uuid",
                (ok_event_id,),
            )
            ok_row = cur.fetchone()
            assert ok_row["status"] == "published"
            assert ok_row["published_at"] is not None

            cur.execute(
                """
                SELECT status, attempts, next_retry_at > NOW() AS in_backoff, last_error
                FROM outbox_events
                WHERE id = %s::uuid
                """,
                (fail_event_id,),
            )
            fail_row = cur.fetchone()
            assert fail_row["status"] == "pending"
            assert int(fail_row["attempts"]) == 1
            assert fail_row["in_backoff"] is True
            assert "503" in str(fail_row["last_error"])

        # 4. Поки діє backoff, воркер не захоплює подію повторно
        res_skip = outbox_relay.process_pending_refund_retries(limit=20, max_attempts=3)
        assert res_skip["claimed"] == 0

        # 5. Імітуємо 2 наступні невдачі → на 3-й спробі подія йде у DLQ 'failed'
        for expected_attempt in (2, 3):
            with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE outbox_events
                    SET next_retry_at = NOW() - INTERVAL '2 seconds'
                    WHERE id = %s::uuid
                    """,
                    (fail_event_id,),
                )
            res_retry = outbox_relay.process_pending_refund_retries(
                limit=20, max_attempts=3
            )
            if expected_attempt == 3:
                assert res_retry["dead_lettered"] >= 1

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT status, attempts, next_retry_at
                FROM outbox_events
                WHERE id = %s::uuid
                """,
                (fail_event_id,),
            )
            dlq_row = cur.fetchone()
            assert dlq_row["status"] == "failed"
            assert int(dlq_row["attempts"]) == 3
            assert dlq_row["next_retry_at"] is None
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "DELETE FROM outbox_events WHERE id = ANY(%s::uuid[])",
                ([ok_event_id, fail_event_id],),
            )


# --- 7. THREADING.BARRIER CONCURRENT CHECKOUT RACE AGAINST REAL STORE_DB ---


def test_h08_concurrent_checkout_race_prevents_overselling() -> None:
    """5 паралельних чекаутів на останній 1 шт. SKU дають рівно 1 × 201 і 4 × 409."""
    # 1. Arrange: створюємо ізольований SKU зі stock_qty=1 на WH-KYIV-HUB і 5 юзерів
    tag = uuid.uuid4().hex[:8]
    product_id: int | None = None
    variant_id: int | None = None
    wh_id: int | None = None
    user_ids: list[int] = []
    order_ids: list[int] = []

    try:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT id FROM categories ORDER BY id LIMIT 1")
            cat_id = int(cur.fetchone()["id"])
            cur.execute("SELECT id FROM locations WHERE code = 'WH-KYIV-HUB' LIMIT 1")
            wh_id = int(cur.fetchone()["id"])

            cur.execute(
                """
                INSERT INTO products (
                    category_id, slug, name, brand, description, status, is_active
                )
                VALUES (
                    %s, %s, %s, 'CORPUS TERRAE', 'Race test item', 'published', TRUE
                )
                RETURNING id
                """,
                (cat_id, f"race-test-{tag}", f"Race Test Item {tag}"),
            )
            product_id = int(cur.fetchone()["id"])

            cur.execute(
                """
                INSERT INTO product_variants (
                    product_id, sku, size, color, weight_grams, price, is_active
                )
                VALUES (%s, %s, 'M', 'Чорний', 450, %s, TRUE)
                RETURNING id
                """,
                (product_id, f"CT-RACE-{tag.upper()}", Decimal("5200.00")),
            )
            variant_id = int(cur.fetchone()["id"])

            cur.execute(
                """
                INSERT INTO inventory (location_id, variant_id, stock_qty, reserved_qty)
                VALUES (%s, %s, 1, 0)
                """,
                (wh_id, variant_id),
            )

        tokens: list[str] = []
        for idx in range(5):
            st_r, _, reg = asgi_request(
                "POST",
                "/api/v1/auth/register",
                body={
                    "email": f"race.{idx}.{tag}@corpusterrae.ua",
                    "password": "RacePassword2026",
                },
            )
            assert st_r == 201
            assert isinstance(reg, dict)
            user_ids.append(int(reg["user"]["id"]))
            tok = str(reg["access_token"])
            tokens.append(tok)

            st_c, _, _ = asgi_request(
                "POST",
                "/api/v1/cart/items",
                headers={"Authorization": f"Bearer {tok}"},
                body={"variant_id": variant_id, "quantity": 1, "mode": "set"},
            )
            assert st_c == 200

        # 2. Act: 5 потоків одночасно проходять threading.Barrier(5) і оформлюють чекаут
        barrier = threading.Barrier(5)
        results: list[tuple[int, dict | str]] = []
        results_lock = threading.Lock()

        def _worker(idx: int, token: str) -> None:
            barrier.wait(timeout=10)
            st, _, data = asgi_request(
                "POST",
                "/api/v1/orders",
                headers={"Authorization": f"Bearer {token}"},
                body={
                    "fulfillment_type": "delivery",
                    "payment_method": "online_card",
                    "provider": "corpus_bank",
                    "carrier": "NovaPoshta",
                    "delivery_city": "Київ",
                    "delivery_branch": "Відділення №1",
                    "recipient_first_name": f"Гонка{idx}",
                    "recipient_last_name": "Тест",
                    "idempotency_key": f"race-{tag}-{idx}",
                },
            )
            with results_lock:
                results.append((st, data))

        threads = [
            threading.Thread(target=_worker, args=(i, tok))
            for i, tok in enumerate(tokens)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
            assert not t.is_alive()

        # 3. Assert: рівно 1 успіх (201), рівно 4 конфлікти (409), нуль оверселу в БД
        statuses = [st for st, _ in results]
        for st, data in results:
            if st == 201 and isinstance(data, dict):
                order_ids.append(int(data["order"]["id"]))

        assert statuses.count(201) == 1, (
            f"Очікували рівно 1 × 201, отримали: {statuses}"
        )
        assert statuses.count(409) == 4, (
            f"Очікували рівно 4 × 409, отримали: {statuses}"
        )
        assert len(order_ids) == 1

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT stock_qty, reserved_qty
                FROM inventory
                WHERE location_id = %s AND variant_id = %s
                """,
                (wh_id, variant_id),
            )
            inv = cur.fetchone()
            assert int(inv["stock_qty"]) == 1
            assert int(inv["reserved_qty"]) == 1
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            for oid in order_ids:
                cur.execute(
                    """
                    DELETE FROM outbox_events
                    WHERE aggregate_id = %s OR payload_json ->> 'order_id' = %s
                    """,
                    (oid, str(oid)),
                )
                cur.execute("DELETE FROM orders WHERE id = %s", (oid,))
            if user_ids:
                cur.execute(
                    "DELETE FROM cart_items WHERE user_id = ANY(%s)", (user_ids,)
                )
                cur.execute("DELETE FROM users WHERE id = ANY(%s)", (user_ids,))
            if variant_id is not None:
                cur.execute(
                    "DELETE FROM inventory WHERE variant_id = %s", (variant_id,)
                )
                cur.execute("DELETE FROM product_variants WHERE id = %s", (variant_id,))
            if product_id is not None:
                cur.execute("DELETE FROM products WHERE id = %s", (product_id,))


# --- 8. POOL TIMEOUTS, LIFO FALLBACK, PROD DOCS/HSTS & EXTRA=FORBID ---


def test_h08_m06_l03_pool_timeouts_prod_headers_and_mass_assignment_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Перевірити таймаути пулу, LifoQueue fallback, prod docs/HSTS та extra=forbid."""
    # 1. Основний пул виставляє lock_timeout=5s і statement_timeout=15s
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SHOW lock_timeout")
        assert cur.fetchone()["lock_timeout"] == "5s"
        cur.execute("SHOW statement_timeout")
        assert cur.fetchone()["statement_timeout"] == "15s"

    # 2. Резервний _LifoConnectionPool коректно працює та повертає з'єднання
    fallback_pool = _LifoConnectionPool(
        app_config.settings.database_url,
        kwargs=_build_conn_kwargs(),
        max_size=2,
        timeout=5.0,
    )
    try:
        with fallback_pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok")
            assert int(cur.fetchone()["ok"]) == 1
    finally:
        fallback_pool.close()

    # 3. У production /docs, /redoc, /openapi.json вимкнено (404), а HSTS увімкнено
    prod_settings = replace(app_config.settings, app_env="production")
    monkeypatch.setattr(app_config, "settings", prod_settings)
    prod_app = create_app()

    for docs_path in ("/docs", "/redoc", "/openapi.json"):
        st_doc, _, _ = asgi_request("GET", docs_path, target_app=prod_app)
        assert st_doc == 404

    st_health, health_headers, _ = asgi_request(
        "GET", "/api/v1/health", target_app=prod_app
    )
    assert st_health == 200
    assert (
        health_headers.get("strict-transport-security")
        == "max-age=31536000; includeSubDomains"
    )

    # 4. Mass-Assignment Guard (extra="forbid") блокує зайві поля в запитах (422)
    st_extra, _, _ = asgi_request(
        "POST",
        "/api/v1/auth/register",
        body={
            "email": f"extra.{uuid.uuid4().hex[:8]}@corpusterrae.ua",
            "password": "StrongPassword2026",
            "role": "admin",
        },
    )
    assert st_extra == 422
