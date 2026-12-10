"""Інтеграційні тести CORPUS CRM: VIP-вебхук, RBAC/IDOR мосту, Outbox і живий :8102."""

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
import uuid

import psycopg
import pytest

from api import app
from core.security import hash_password
from db.connection import get_connection
from services import crm_client
from services.crm_client import sign_crm_payload


def _asgi_request(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict]:
    """Виконати реальний HTTP-запит через FastAPI ASGI без мережевого сокета."""
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    if body and not any(k == b"content-type" for k, _ in raw_headers):
        raw_headers.append((b"content-type", b"application/json"))

    query_string = b""
    route_path = path
    if "?" in path:
        route_path, qs = path.split("?", 1)
        query_string = qs.encode("latin-1")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": route_path,
        "raw_path": route_path.encode("latin-1"),
        "query_string": query_string,
        "headers": raw_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }

    sent = False
    status_code = 500
    chunks: list[bytes] = []

    async def receive() -> dict:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    asyncio.run(app(scope, receive, send))
    raw_resp = b"".join(chunks).decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw_resp) if raw_resp else {}
    except json.JSONDecodeError:
        parsed = {"raw": raw_resp}
    return status_code, parsed


def _login(email: str, password: str) -> str:
    """Увійти під тестовим акаунтом магазину та повернути access_token."""
    status, data = _asgi_request(
        "POST",
        "/api/v1/auth/login",
        body=json.dumps({"email": email, "password": password}).encode("utf-8"),
    )
    assert status == 200, data
    return data["access_token"]


def _cleanup_tokens(emails: list[str]) -> None:
    """Прибрати свіжі тестові refresh-токени (не чіпаючи дані користувача)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM refresh_tokens
            WHERE user_id IN (SELECT id FROM users WHERE email = ANY(%s))
              AND created_at > now() - INTERVAL '5 minutes'
            """,
            (emails,),
        )


def _live_crm_request(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    raw_body: bytes | None = None,
) -> tuple[int, dict]:
    """Виконати реальний HTTP-запит до живого CORPUS CRM (:8102) без проксі."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req_headers = dict(headers or {})
    data = raw_body
    if data is None and payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(
        f"http://127.0.0.1:8102{path}",
        data=data,
        method=method,
        headers=req_headers,
    )
    try:
        with opener.open(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return exc.code, parsed


def _is_live_crm_available() -> bool:
    """Перевірити, чи запущений живий контейнер CORPUS CRM на :8102."""
    try:
        status, data = _live_crm_request("GET", "/api/v1/health")
        return status == 200 and data.get("service") == "corpus_crm"
    except Exception:  # noqa: BLE001
        return False


# --- 1. STORE WEBHOOK: ПІДПИСАНИЙ VIP-АПГРЕЙД + ANTI-REPLAY ---


def test_store_crm_vip_webhook_security_and_idempotency() -> None:
    """Перевіряємо HMAC+Timestamp захист і ідемпотентний VIP-апгрейд у store_db."""
    # 1. Створюємо ізольованого тимчасового тестового клієнта (standard)
    test_email = f"crm-vip-{uuid.uuid4().hex[:8]}@test.corpusterrae.ua"
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (email, password_hash, full_name, role, customer_tier)
            VALUES (%s, %s, 'Тест ВІП', 'customer', 'standard')
            RETURNING id
            """,
            (test_email, hash_password("testpass123")),
        )
        test_uid = int(cur.fetchone()["id"])

    try:
        payload = json.dumps(
            {
                "event_id": str(uuid.uuid4()),
                "event_type": "customer.vip_upgraded",
                "external_user_id": test_uid,
                "tier": "vip",
            }
        ).encode("utf-8")

        # 2. Невалідний підпис і прострочений timestamp (400 с тому) відхиляються 401
        st_bad, _ = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            headers={
                "X-Corpus-Crm-Timestamp": str(int(time.time())),
                "X-Corpus-Crm-Signature": "sha256=deadbeef",
            },
            body=payload,
        )
        assert st_bad == 401

        old_ts = str(int(time.time()) - 400)
        st_old, _ = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            headers={
                "X-Corpus-Crm-Timestamp": old_ts,
                "X-Corpus-Crm-Signature": sign_crm_payload(payload, old_ts),
            },
            body=payload,
        )
        assert st_old == 401

        # 3. Валідний Timestamp-HMAC підпис підвищує користувача до vip
        fresh_ts = str(int(time.time()))
        fresh_sig = sign_crm_payload(payload, fresh_ts)
        st_ok, data_ok = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            headers={
                "X-Corpus-Crm-Timestamp": fresh_ts,
                "X-Corpus-Crm-Signature": fresh_sig,
            },
            body=payload,
        )
        assert st_ok == 200, data_ok
        assert data_ok["customer_tier"] == "vip"
        assert data_ok["upgraded"] is True

        # 4. Повторний виклик ідемпотентний (upgraded=False, статус залишається vip)
        st_dup, data_dup = _asgi_request(
            "POST",
            "/api/v1/webhooks/corpus-crm",
            headers={
                "X-Corpus-Crm-Timestamp": fresh_ts,
                "X-Corpus-Crm-Signature": fresh_sig,
            },
            body=payload,
        )
        assert st_dup == 200
        assert data_dup["upgraded"] is False
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (test_uid,))


# --- 2. STORE CRM BRIDGE: RBAC, IDOR ТА ЗАХИСТ ЧЕРГИ БАНКУ ---


def test_crm_bridge_rbac_and_idor_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Перевіряємо 401/403 RBAC і IDOR-захист на мості Store ↔ CRM."""
    # 1. Анонімні запити до клієнтських і адмін CRM-маршрутів відхиляються 401
    for method, path in (
        ("GET", "/api/v1/back-in-stock"),
        ("GET", "/api/v1/support/tickets"),
        ("GET", "/api/v1/support/notifications"),
        ("POST", "/api/v1/admin/crm/backfill"),
        ("POST", "/api/v1/admin/crm/sync-outbox"),
    ):
        st, _ = _asgi_request(method, path)
        assert st == 401, f"{method} {path} -> {st}"

    client_token = _login("client@corpusterrae.ua", "corpus2026")
    try:
        # 2. Звичайний клієнт не може запускати адмін backfill / sync-outbox (403)
        st_bf, _ = _asgi_request(
            "POST",
            "/api/v1/admin/crm/backfill",
            headers={"Authorization": f"Bearer {client_token}"},
        )
        assert st_bf == 403

        st_rl, _ = _asgi_request(
            "POST",
            "/api/v1/admin/crm/sync-outbox",
            headers={"Authorization": f"Bearer {client_token}"},
        )
        assert st_rl == 403

        # 3. Неіснуючий або чернетковий SKU в Back-in-Stock дає 404
        st_nf, _ = _asgi_request(
            "POST",
            "/api/v1/back-in-stock",
            headers={"Authorization": f"Bearer {client_token}"},
            body=json.dumps({"variant_id": 99999999}).encode("utf-8"),
        )
        assert st_nf == 404

        # 4. IDOR: клієнт не може прив'язати чужий order_id до тікета (404)
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT o.id
                FROM orders o
                JOIN users u ON u.id = o.user_id
                WHERE u.email <> 'client@corpusterrae.ua'
                LIMIT 1
                """
            )
            foreign_row = cur.fetchone()
        if foreign_row is not None:
            st_idor, _ = _asgi_request(
                "POST",
                "/api/v1/support/tickets",
                headers={"Authorization": f"Bearer {client_token}"},
                body=json.dumps(
                    {
                        "order_id": int(foreign_row["id"]),
                        "subject": "Чуже замовлення",
                        "category": "order",
                        "message": "Спроба IDOR",
                    }
                ).encode("utf-8"),
            )
            assert st_idor == 404

        # 5. Валідний тікет без замовлення проксіюється в crm_client і повертає 201
        monkeypatch.setattr(
            crm_client,
            "create_support_ticket",
            lambda payload: {"ticket": {"id": 777, "subject": payload["subject"]}},
        )
        st_ok, data_ok = _asgi_request(
            "POST",
            "/api/v1/support/tickets",
            headers={"Authorization": f"Bearer {client_token}"},
            body=json.dumps(
                {
                    "subject": "Підбір розміру пальта",
                    "category": "sizing",
                    "message": "Підкажіть заміри розміру M",
                }
            ).encode("utf-8"),
        )
        assert st_ok == 201, data_ok
        assert data_ok["ticket"]["id"] == 777
    finally:
        _cleanup_tokens(["client@corpusterrae.ua"])


def test_outbox_relay_never_touches_bank_refund_retry_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Перевіряємо, що Outbox Relay лишає payment.refund_retry_required у pending."""
    # 1. Вставляємо дві синтетичні pending-події: банківський ретрай і CRM-подію
    bank_event_id = str(uuid.uuid4())
    crm_event_id = str(uuid.uuid4())
    dispatched: list[str] = []

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO outbox_events (
                id, aggregate_type, aggregate_id, event_type, payload_json, status
            )
            VALUES
                (
                    %s::uuid, 'order', 999991,
                    'payment.refund_retry_required', '{}'::jsonb, 'pending'
                ),
                (
                    %s::uuid, 'collection', 999992,
                    'collection.published', '{"code":"TEST"}'::jsonb, 'pending'
                )
            """,
            (bank_event_id, crm_event_id),
        )

    admin_token = _login("admin@corpusterrae.ua", "admin2026")
    try:
        monkeypatch.setattr(
            crm_client,
            "dispatch_outbox_event",
            lambda env: dispatched.append(env["event_id"]) or {"ok": True},
        )
        st, data = _asgi_request(
            "POST",
            "/api/v1/admin/crm/sync-outbox?limit=200",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert st == 200, data
        assert crm_event_id in dispatched
        assert bank_event_id not in dispatched

        with get_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id::text, status FROM outbox_events WHERE id = ANY(%s::uuid[])",
                ([bank_event_id, crm_event_id],),
            )
            statuses = {r["id"]: r["status"] for r in cur.fetchall()}
        assert statuses[bank_event_id] == "pending"
        assert statuses[crm_event_id] == "published"
    finally:
        with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "DELETE FROM outbox_events WHERE id = ANY(%s::uuid[])",
                ([bank_event_id, crm_event_id],),
            )
        _cleanup_tokens(["admin@corpusterrae.ua"])


# --- 3. ЖИВИЙ E2E ТЕСТ КОНТЕЙНЕРА CORPUS CRM (:8102) ---


def test_live_corpus_crm_auth_events_back_in_stock_and_tickets() -> None:
    """E2E живого CORPUS CRM (:8102): auth, idempotent LTV/VIP, BIS і тікети."""
    if not _is_live_crm_available():
        pytest.skip("Контейнер CORPUS CRM (:8102) не запущений")

    # 1. Закритий периметр: без токена всі CRM-ендпоінти повертають 401
    for path in (
        "/api/v1/crm/overview",
        "/api/v1/crm/customers",
        "/api/v1/crm/tickets",
        "/api/v1/crm/communications",
    ):
        st, _ = _live_crm_request("GET", path)
        assert st == 401, f"{path} має вимагати авторизацію, отримано {st}"

    # 2. Вхід автономного оператора CRM -> перевірка /auth/me -> успіх
    st_login, login_data = _live_crm_request(
        "POST",
        "/api/v1/auth/login",
        payload={"email": "crm.lead@corpusterrae.ua", "password": "crm2026"},
    )
    assert st_login == 200, login_data
    op_token = login_data["access_token"]
    op_headers = {"Authorization": f"Bearer {op_token}"}

    st_me, me_data = _live_crm_request("GET", "/api/v1/auth/me", headers=op_headers)
    assert st_me == 200
    assert me_data["operator"]["email"] == "crm.lead@corpusterrae.ua"

    # 3. Підписана подія payment.succeeded: дедуплікація та авто-VIP (>= 25000 UAH)
    synth_uid = 900_000 + (int(time.time()) % 90_000)
    synth_order_id = synth_uid
    synth_email = f"e2e-crm-{synth_uid}@test.corpusterrae.ua"
    synth_sku = f"CT-BIS-{synth_uid}"
    event_id = str(uuid.uuid4())
    supply_event_id = str(uuid.uuid4())
    order_state_ns = uuid.UUID("7c8b2e5a-4f10-4b88-9b71-2a3d4e5f6a7b")
    order_paid_marker = str(uuid.uuid5(order_state_ns, f"order:{synth_order_id}:paid"))
    try:
        pay_event = {
            "event_id": event_id,
            "event_type": "payment.succeeded",
            "source_service": "corpus_terrae",
            "payload": {
                "order_id": synth_order_id,
                "tracking_number": "20450999999999",
            },
            "customer": {
                "external_user_id": synth_uid,
                "email": synth_email,
                "full_name": "E2E Тест Клієнт",
                "phone": "+380991112233",
                "tier": "standard",
            },
            "order": {
                "order_id": synth_order_id,
                "status": "paid",
                "total": "26500.00",
                "channel": "web",
            },
        }
        raw_pay = json.dumps(pay_event, ensure_ascii=False).encode("utf-8")
        ts = str(int(time.time()))
        sig = sign_crm_payload(raw_pay, ts)
        svc_headers = {
            "Content-Type": "application/json",
            "X-Corpus-Crm-Key": "cc_live_corpus_terrae_crm_key_2026",
            "X-Corpus-Crm-Timestamp": ts,
            "X-Corpus-Crm-Signature": sig,
        }

        st_ev1, ev1 = _live_crm_request(
            "POST", "/api/v1/events", headers=svc_headers, raw_body=raw_pay
        )
        assert st_ev1 == 200, ev1
        assert ev1["duplicate"] is False
        assert ev1["vip_promoted"] is True

        # Повторна доставка того самого event_id не подвоює LTV
        st_ev2, ev2 = _live_crm_request(
            "POST", "/api/v1/events", headers=svc_headers, raw_body=raw_pay
        )
        assert st_ev2 == 200
        assert ev2["duplicate"] is True

        st_cust, cust_list = _live_crm_request(
            "GET", f"/api/v1/crm/customers?q={synth_email}", headers=op_headers
        )
        assert st_cust == 200
        assert len(cust_list["customers"]) == 1
        assert cust_list["customers"][0]["lifetime_value"] == 26500.0
        assert cust_list["customers"][0]["tier"] == "vip"

        # 4. Back-in-Stock: підписка -> подія supply.received -> статус notified
        internal_headers = {"X-Corpus-Crm-Key": "cc_live_corpus_terrae_crm_key_2026"}
        st_bis, bis_res = _live_crm_request(
            "POST",
            "/api/v1/internal/back-in-stock",
            headers=internal_headers,
            payload={
                "external_user_id": synth_uid,
                "email": synth_email,
                "full_name": "E2E Тест Клієнт",
                "tier": "vip",
                "variant_id": 888001,
                "sku": synth_sku,
                "product_id": 88801,
                "product_name": "E2E Тест Пальто",
                "size": "L",
                "color": "Graphite",
            },
        )
        assert st_bis == 201, bis_res
        assert bis_res["subscribed"] is True

        supply_event = {
            "event_id": supply_event_id,
            "event_type": "supply.received",
            "source_service": "corpus_terrae",
            "payload": {"sku": synth_sku, "quantity": 5},
            "variant": {"variant_id": 888001, "sku": synth_sku},
        }
        raw_sup = json.dumps(supply_event, ensure_ascii=False).encode("utf-8")
        ts_sup = str(int(time.time()))
        st_sup, sup_res = _live_crm_request(
            "POST",
            "/api/v1/events",
            headers={
                "Content-Type": "application/json",
                "X-Corpus-Crm-Key": "cc_live_corpus_terrae_crm_key_2026",
                "X-Corpus-Crm-Timestamp": ts_sup,
                "X-Corpus-Crm-Signature": sign_crm_payload(raw_sup, ts_sup),
            },
            raw_body=raw_sup,
        )
        assert st_sup == 200, sup_res
        assert sup_res["back_in_stock_notified"] == 1

        # 5. Тікет підтримки -> відповідь оператора -> сповіщення -> logout (401)
        st_tk, tk_res = _live_crm_request(
            "POST",
            "/api/v1/internal/tickets",
            headers=internal_headers,
            payload={
                "external_user_id": synth_uid,
                "email": synth_email,
                "full_name": "E2E Тест Клієнт",
                "tier": "vip",
                "subject": "E2E Питання по розміру",
                "category": "sizing",
                "message": "Який розмір краще взяти?",
            },
        )
        assert st_tk == 201, tk_res
        ticket_id = tk_res["ticket"]["id"]
        assert tk_res["ticket"]["priority"] == "high"

        st_rep, rep_res = _live_crm_request(
            "POST",
            f"/api/v1/crm/tickets/{ticket_id}/messages",
            headers=op_headers,
            payload={"body": "Рекомендуємо розмір L для вільної посадки."},
        )
        assert st_rep == 201, rep_res

        st_notif, notif_res = _live_crm_request(
            "GET",
            f"/api/v1/internal/customers/{synth_uid}/notifications",
            headers=internal_headers,
        )
        assert st_notif == 200
        templates = {n["template_key"] for n in notif_res["notifications"]}
        assert {
            "payment_succeeded",
            "vip_upgrade",
            "back_in_stock",
            "ticket_reply",
        } <= templates

        st_out, _ = _live_crm_request("POST", "/api/v1/auth/logout", headers=op_headers)
        assert st_out == 200
        st_after, _ = _live_crm_request("GET", "/api/v1/auth/me", headers=op_headers)
        assert st_after == 401
    finally:
        crm_dsn = os.getenv(
            "CRM_DATABASE_URL",
            "postgresql://crm_app:crm_app_dev_pass@127.0.0.1:5435/crm_db",
        )
        with psycopg.connect(crm_dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM crm_customers WHERE external_user_id = %s",
                (synth_uid,),
            )
            cur.execute(
                "DELETE FROM processed_events WHERE event_id = ANY(%s::uuid[])",
                ([event_id, supply_event_id, order_paid_marker],),
            )
            cur.execute(
                "DELETE FROM crm_sessions WHERE revoked_at IS NOT NULL "
                "AND created_at > now() - INTERVAL '10 minutes'"
            )
