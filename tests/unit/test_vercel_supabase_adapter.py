"""Юніт-тести адаптації CORPUS STORE під Vercel Functions та Supabase Supavisor."""

import importlib.util
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from conftest import asgi_request
from core import config as app_config
from db import connection as db_connection
from services import outbox_relay

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_vercel_entrypoint_exports_app_without_fs_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Кореневий main.py експортує FastAPI app без записів на read-only ФС."""
    # 1. Емулюємо read-only ФС Vercel та вимкнення DDL на старті
    monkeypatch.setenv("SKIP_STARTUP_DDL", "1")
    monkeypatch.setenv("VERCEL", "1")

    def _forbid_mkdir(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("Read-only file system")

    monkeypatch.setattr(Path, "mkdir", _forbid_mkdir)

    # 2. Завантажуємо main.py як окремий модуль і перевіряємо експорт FastAPI app
    entrypoint_path = REPO_ROOT / "main.py"
    spec = importlib.util.spec_from_file_location("vercel_main_probe", entrypoint_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert isinstance(module.app, FastAPI)
    assert module.app.title.startswith("CORPUS TERRAE")


@pytest.mark.parametrize(
    ("dsn", "pooler_env", "expected_pooled"),
    [
        (
            "postgresql://u:p@aws-0-eu-central-1.pooler.supabase.com:6543/postgres",
            "",
            True,
        ),
        ("postgresql://u:p@db.internal:6543/postgres", "", True),
        (
            "postgresql://u:p@aws-0-eu-central-1.pooler.supabase.com:5432/postgres",
            "",
            True,
        ),
        ("postgresql://u:p@localhost:5433/store_db", "1", True),
        ("postgresql://u:p@localhost:5433/store_db", "0", False),
        ("dbname=store_db", "", False),
    ],
)
def test_supavisor_pooler_detection_and_conn_kwargs(
    monkeypatch: pytest.MonkeyPatch,
    dsn: str,
    pooler_env: str,
    expected_pooled: bool,
) -> None:
    """Supavisor задає prepare_threshold=None і прибирає startup options."""
    # 1. Задаємо середовище перевірки без сторонніх змінних DB_SCHEMA
    monkeypatch.delenv("DB_SCHEMA", raising=False)
    if pooler_env:
        monkeypatch.setenv("DB_TRANSACTION_POOLER", pooler_env)
    else:
        monkeypatch.delenv("DB_TRANSACTION_POOLER", raising=False)

    # 2. Перевіряємо детекцію пулера й згенеровані параметри psycopg
    assert db_connection.is_transaction_pooler(dsn) is expected_pooled
    kwargs = db_connection._build_conn_kwargs(dsn)
    if expected_pooled:
        assert kwargs.get("prepare_threshold") is None
        assert "prepare_threshold" in kwargs
        assert "options" not in kwargs
    else:
        assert "prepare_threshold" not in kwargs
        assert "lock_timeout=5000" in kwargs["options"]
        assert "statement_timeout=15000" in kwargs["options"]


def test_pool_sizes_for_vercel_and_local_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """На Vercel пул тримає 0..4 з'єднання, у Docker — 2..20, з env-перевизначенням."""
    # 1. Локальний Docker-дефолт
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("DB_POOL_MIN_SIZE", raising=False)
    monkeypatch.delenv("DB_POOL_MAX_SIZE", raising=False)
    assert db_connection._resolve_pool_sizes() == (2, 20)

    # 2. Serverless-дефолт на Vercel
    monkeypatch.setenv("VERCEL", "1")
    assert db_connection._resolve_pool_sizes() == (0, 4)

    # 3. Явне перевизначення через змінні середовища
    monkeypatch.setenv("DB_POOL_MIN_SIZE", "1")
    monkeypatch.setenv("DB_POOL_MAX_SIZE", "6")
    assert db_connection._resolve_pool_sizes() == (1, 6)


def test_db_schema_validation_and_supavisor_search_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DB_SCHEMA суворо валідується та виставляє SET search_path під Supavisor."""
    # 1. Невалідна назва схеми відхиляється ValueError до побудови SQL
    monkeypatch.setenv("DB_SCHEMA", "store; DROP TABLE users")
    with pytest.raises(ValueError, match="DB_SCHEMA"):
        db_connection._resolve_db_schema()

    # 2. Валідна назва схеми під Supavisor виконує безпечний SET search_path
    monkeypatch.setenv("DB_SCHEMA", "store")
    monkeypatch.setenv("DB_TRANSACTION_POOLER", "1")

    executed: list[str] = []

    class _FakeConn:
        def execute(self, query: Any) -> None:
            executed.append(str(query))

    class _FakePool:
        @contextmanager
        def connection(self):
            yield _FakeConn()

    monkeypatch.setattr(db_connection, "_get_pool", lambda: _FakePool())

    with db_connection.get_connection() as conn:
        assert isinstance(conn, _FakeConn)

    assert len(executed) == 1
    assert "SET search_path TO" in executed[0]
    assert "store" in executed[0]


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_internal_outbox_drain_auth_and_execution(
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    """GET/POST /api/v1/internal/outbox/drain вимагає CRON_SECRET або CRM-ключ."""
    # 1. Підміняємо воркери детермінованими відповідями без реальних HTTP-викликів
    fake_crm = {
        "claimed": 2,
        "published": 2,
        "failed": 0,
        "dead_lettered": 0,
        "last_error": None,
    }
    fake_refund = {
        "claimed": 1,
        "published": 1,
        "failed": 0,
        "dead_lettered": 0,
        "last_error": None,
    }
    monkeypatch.setattr(outbox_relay, "relay_once", lambda *, limit=50: fake_crm)
    monkeypatch.setattr(
        outbox_relay,
        "process_pending_refund_retries",
        lambda *, limit=20: fake_refund,
    )
    monkeypatch.setenv("CRON_SECRET", "vercel_cron_secret_2026_test")

    # 2. Без заголовків авторизації — 401 Unauthorized
    st_unauth, _, _ = asgi_request(method, "/api/v1/internal/outbox/drain")
    assert st_unauth == 401

    # 3. Невірний Bearer або невірний CRM-ключ — 403 Forbidden
    st_bad_bearer, _, _ = asgi_request(
        method,
        "/api/v1/internal/outbox/drain",
        headers={"Authorization": "Bearer wrong-secret"},
    )
    assert st_bad_bearer == 403

    st_bad_crm, _, _ = asgi_request(
        method,
        "/api/v1/internal/outbox/drain",
        headers={"X-Corpus-Crm-Key": "wrong-crm-key"},
    )
    assert st_bad_crm == 403

    # 4. Валідний CRON_SECRET через Bearer — 200 OK і типізована відповідь
    st_cron, _, body_cron = asgi_request(
        method,
        "/api/v1/internal/outbox/drain",
        headers={"Authorization": "Bearer vercel_cron_secret_2026_test"},
    )
    assert st_cron == 200
    assert isinstance(body_cron, dict)
    assert body_cron["ok"] is True
    assert body_cron["crm_outbox"]["published"] == 2
    assert body_cron["refund_retries"]["published"] == 1

    # 5. Валідний X-Corpus-Crm-Key — 200 OK
    st_crm, _, body_crm = asgi_request(
        method,
        "/api/v1/internal/outbox/drain",
        headers={"X-Corpus-Crm-Key": app_config.settings.crm_service_key},
    )
    assert st_crm == 200
    assert isinstance(body_crm, dict)
    assert body_crm["ok"] is True

    # 6. При порожньому CRON_SECRET Bearer-доступ повністю вимкнено (fail-closed)
    monkeypatch.setenv("CRON_SECRET", "")
    st_empty_cron, _, _ = asgi_request(
        method,
        "/api/v1/internal/outbox/drain",
        headers={"Authorization": "Bearer any-value"},
    )
    assert st_empty_cron == 403


def test_outbox_drain_handles_transient_errors_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Збій віддаленого CRM або Bank у drain_once повертає ok=False замість 500."""

    # 1. Емулюємо транзитний обрив обох віддалених сервісів
    def _boom_crm(*, limit: int = 50) -> dict:
        raise TimeoutError(f"CRM timeout (limit={limit})")

    def _boom_bank(*, limit: int = 20) -> dict:
        raise ConnectionError(f"Bank unreachable (limit={limit})")

    monkeypatch.setattr(outbox_relay, "relay_once", _boom_crm)
    monkeypatch.setattr(outbox_relay, "process_pending_refund_retries", _boom_bank)
    monkeypatch.setenv("CRON_SECRET", "vercel_cron_secret_2026_test")

    # 2. Ендпоінт повертає 200 із деталями помилки, а не 500 Internal Server Error
    status, _, body = asgi_request(
        "GET",
        "/api/v1/internal/outbox/drain",
        headers={"Authorization": "Bearer vercel_cron_secret_2026_test"},
    )
    assert status == 200
    assert isinstance(body, dict)
    assert body["ok"] is False
    assert body["crm_outbox"]["failed"] == 1
    assert "CRM timeout" in (body["crm_outbox"]["last_error"] or "")
    assert body["refund_retries"]["failed"] == 1
    assert "Bank unreachable" in (body["refund_retries"]["last_error"] or "")


def test_inline_flush_flag_and_vercel_cors_csp_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Перевірити прапорці inline-дренажу та CORS/CSP заголовки для Vercel."""
    # 1. Прапорець inline-дренажу вмикається лише на Vercel або OUTBOX_INLINE_FLUSH=1
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("OUTBOX_INLINE_FLUSH", raising=False)
    assert outbox_relay.should_inline_flush() is False

    monkeypatch.setenv("VERCEL", "1")
    assert outbox_relay.should_inline_flush() is True

    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("OUTBOX_INLINE_FLUSH", "1")
    assert outbox_relay.should_inline_flush() is True

    # 2. CORS приймає *.vercel.app, а CSP включає https://*.vercel.app у connect-src
    status, headers, _ = asgi_request(
        "GET",
        "/api/v1/config",
        headers={"Origin": "https://corpus-store-preview.vercel.app"},
    )
    assert status == 200
    assert (
        headers.get("access-control-allow-origin")
        == "https://corpus-store-preview.vercel.app"
    )
    csp = headers.get("content-security-policy", "")
    assert "https://*.vercel.app" in csp
