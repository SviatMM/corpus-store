"""Інтеграційні тести глибокого логування, X-Request-ID та sync-orders у CRM."""

import io
import json
import logging
import urllib.request
from dataclasses import replace
from typing import Any

import pytest

from conftest import asgi_request
from core import config as app_config
from core.logging_setup import (
    HealthCheckAccessFilter,
    JsonStoreFormatter,
    install_health_check_filter,
)
from core.request_context import reset_request_context, set_request_context
from db import connection as db_conn
from repositories import crm_outbox_repo
from services import bank_client, crm_client


def _login_admin() -> tuple[str, int]:
    """Увійти під адміном і повернути (access_token, user_id)."""
    st, _, data = asgi_request(
        "POST",
        "/api/v1/auth/login",
        body={"email": "admin@corpusterrae.ua", "password": "admin2026"},
    )
    assert st == 200, data
    assert isinstance(data, dict)
    return str(data["access_token"]), int(data["user"]["id"])


def test_health_check_access_filter_and_json_formatter() -> None:
    """HealthCheckAccessFilter ховає 200 /api/v1/health, але пропускає 503 і API."""
    # 1. Перевіряємо структурований кортеж uvicorn.access (200 vs 503 vs реальний API)
    flt = HealthCheckAccessFilter()
    rec_health_200 = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/api/v1/health", "1.1", 200),
        None,
    )
    rec_health_503 = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/api/v1/health", "1.1", 503),
        None,
    )
    rec_api_200 = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", "/api/v1/products", "1.1", 200),
        None,
    )
    assert flt.filter(rec_health_200) is False
    assert flt.filter(rec_health_503) is True
    assert flt.filter(rec_api_200) is True

    # 2. Перевіряємо ідемпотентне підключення фільтра та валідний JSON-форматер
    install_health_check_filter()
    install_health_check_filter()
    access_logger = logging.getLogger("uvicorn.access")
    filters = [
        f for f in access_logger.filters if isinstance(f, HealthCheckAccessFilter)
    ]
    assert len(filters) == 1

    formatter = JsonStoreFormatter()
    rec_json = logging.LogRecord(
        "corpus.http",
        logging.INFO,
        __file__,
        1,
        "[HTTP] test",
        (),
        None,
    )
    rec_json.request_id = "trace-store-json-1"
    rec_json.sql_count = 3
    parsed = json.loads(formatter.format(rec_json))
    assert parsed["service"] == "corpus_store"
    assert parsed["request_id"] == "trace-store-json-1"
    assert parsed["sql_count"] == 3


def test_structured_http_sql_metrics_and_outbound_request_id(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """HTTP-лог містить sql>=1, slow SQL логується, X-Request-ID летить у Bank/CRM."""
    # 1. Реальний запит /api/v1/products фіксує [HTTP] [req=...] із sql>=1
    monkeypatch.setattr(
        app_config,
        "settings",
        replace(app_config.settings, log_http=True),
    )
    trace_id = "store-trace-obs-42"
    with caplog.at_level(logging.INFO, logger="corpus.http"):
        st, headers, _ = asgi_request(
            "GET",
            "/api/v1/products?limit=2",
            headers={"X-Request-ID": trace_id},
        )
    assert st == 200
    assert headers.get("x-request-id") == trace_id
    lines = [
        rec.message
        for rec in caplog.records
        if "[HTTP]" in rec.message and f"[req={trace_id}]" in rec.message
    ]
    assert lines
    assert "sql=" in lines[-1]
    assert "sql=0" not in lines[-1]

    # 2. Перевіряємо наскрізне прокидання X-Request-ID у bank_client і crm_client
    captured_headers: list[dict[str, str]] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _FakeOpener:
        def open(self, req: urllib.request.Request, timeout: int = 5):
            _ = timeout
            captured_headers.append({k.lower(): v for k, v in req.header_items()})
            return _FakeResp(b'{"ok": true}')

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_args: _FakeOpener())
    tokens = set_request_context("trace-cross-service-77")
    try:
        bank_client.fetch_bank_dashboard()
        crm_client.sync_orders_backfill([])
    finally:
        reset_request_context(tokens)

    assert len(captured_headers) == 2
    assert captured_headers[0].get("x-request-id") == "trace-cross-service-77"
    assert captured_headers[1].get("x-request-id") == "trace-cross-service-77"

    # 3. Перевіряємо, що icons.js віддається статикою з кодом 200 OK
    st_icon, _, _ = asgi_request("GET", "/static/js/icons.js")
    assert st_icon == 200


def test_orders_backfill_snapshot_and_admin_sync_orders_rbac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Знімок замовлень відповідає контракту BackfillOrderItem, а роут — AdminOnly."""
    # 1. Без авторизації -> 401
    st_anon, _, _ = asgi_request("POST", "/api/v1/admin/crm/sync-orders")
    assert st_anon == 401

    # 2. Перевіряємо контракт load_backfill_orders_snapshot() на реальній store_db
    snapshot = crm_outbox_repo.load_backfill_orders_snapshot(limit=5)
    assert isinstance(snapshot, list)
    if snapshot:
        sample = snapshot[0]
        for key in (
            "external_order_id",
            "external_user_id",
            "customer_email",
            "status",
            "payment_status",
            "channel",
            "total",
            "items_summary",
            "ordered_at",
        ):
            assert key in sample

    # 3. Під адміном POST /api/v1/admin/crm/sync-orders викликає sync_orders_backfill
    token, admin_id = _login_admin()
    captured: dict[str, Any] = {}

    def _fake_sync(orders: list[dict]) -> dict:
        captured["count"] = len(orders)
        return {"ok": True, "synced_orders": len(orders)}

    monkeypatch.setattr(crm_client, "sync_orders_backfill", _fake_sync)
    try:
        st_ok, _, body = asgi_request(
            "POST",
            "/api/v1/admin/crm/sync-orders?limit=10",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert st_ok == 200, body
        assert isinstance(body, dict)
        assert body["ok"] is True
        assert body["sent_orders"] == captured["count"]
    finally:
        with db_conn.get_connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM refresh_tokens WHERE user_id = %s", (admin_id,))
