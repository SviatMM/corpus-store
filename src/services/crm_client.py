"""HTTP-адаптер і Timestamp-HMAC верифікатор для мікросервісу CORPUS CRM."""

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request

from core.config import settings
from core.exceptions import StoreError
from core.request_context import get_current_request_id

logger = logging.getLogger("corpus.crm_client")
_HMAC_MAX_SKEW_SECONDS = 300


def sign_crm_payload(raw_body: bytes, timestamp: str, secret: str | None = None) -> str:
    """Підписати тіло HTTP-події для CORPUS CRM через Timestamp-bound HMAC-SHA256."""
    key = settings.crm_webhook_secret if secret is None else secret
    signed_input = timestamp.encode("utf-8") + b"." + raw_body
    digest = hmac.new(
        key.encode("utf-8"),
        signed_input,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_crm_webhook_signature(
    raw_body: bytes,
    timestamp_header: str,
    signature_header: str,
    *,
    secret: str | None = None,
    now_ts: int | None = None,
    max_skew_seconds: int = _HMAC_MAX_SKEW_SECONDS,
) -> bool:
    """Перевірити HMAC-SHA256 підпис і timestamp-вікно (±300 с) від CORPUS CRM."""
    # 1. Валідуємо формат заголовків та цілочисельний timestamp
    if not timestamp_header or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    try:
        ts_val = int(timestamp_header.strip())
    except ValueError:
        return False

    # 2. Перевіряємо захист від Replay Attack у вікні ±300 секунд
    current_ts = int(time.time()) if now_ts is None else now_ts
    if abs(current_ts - ts_val) > max_skew_seconds:
        return False

    # 3. Порівнюємо очікуваний і отриманий дайджест у constant-time
    expected = sign_crm_payload(raw_body, str(ts_val), secret=secret)
    return hmac.compare_digest(expected, signature_header.strip())


def _call_crm_api(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    sign_hmac: bool = False,
    timeout: int = 5,
    request_id: str | None = None,
) -> dict:
    """Виконати service-to-service запит до CORPUS CRM без системного проксі."""
    # 1. Готуємо заголовки X-Corpus-Crm-Key, X-Request-ID і опційний HMAC-підпис
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"X-Corpus-Crm-Key": settings.crm_service_key}
    trace_id = request_id or get_current_request_id()
    if trace_id:
        headers["X-Request-ID"] = trace_id
    raw: bytes | None = None
    if payload is not None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    if sign_hmac:
        timestamp = str(int(time.time()))
        headers["X-Corpus-Crm-Timestamp"] = timestamp
        headers["X-Corpus-Crm-Signature"] = sign_crm_payload(raw or b"", timestamp)

    req = urllib.request.Request(
        f"{settings.crm_api_url}{path}",
        data=raw,
        method=method,
        headers=headers,
    )

    # 2. Виконуємо виклик і переводимо помилки зв'язку/HTTP у доменний StoreError
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except json.JSONDecodeError:
            detail = body
        status = 502 if exc.code in (401, 403) or exc.code >= 500 else exc.code
        raise StoreError(f"CORPUS CRM відхилив запит: {detail}", status) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Не вдалося з'єднатися з CORPUS CRM: %s", exc)
        raise StoreError(
            "Сервіс CORPUS CRM тимчасово недоступний. Перевірте контейнер crm.",
            status_code=503,
        ) from exc


def dispatch_outbox_event(envelope: dict) -> dict:
    """Доставити підписану подію Outbox Relay у CORPUS CRM."""
    raw_eid = str(envelope.get("event_id") or "").replace("-", "")[:12]
    trace_id = f"outbox-{raw_eid}" if raw_eid else None
    return _call_crm_api(
        "POST", "/api/v1/events", envelope, sign_hmac=True, request_id=trace_id
    )


def sync_backfill_customers(customers: list[dict]) -> dict:
    """Передати пакетний знімок клієнтів та LTV для backfill у CORPUS CRM."""
    return _call_crm_api(
        "POST",
        "/api/v1/sync/backfill",
        {"customers": customers},
        timeout=10,
    )


def sync_orders_backfill(orders: list[dict]) -> dict:
    """Передати пакетний знімок замовлень для RO-проєкції crm_orders у CORPUS CRM."""
    return _call_crm_api(
        "POST",
        "/api/v1/sync/orders",
        {"orders": orders},
        timeout=15,
    )


def sync_supply_backfill(shipments: list[dict]) -> dict:
    """Передати пакетний знімок поставок і погрузок у RO-проєкцію CORPUS CRM."""
    return _call_crm_api(
        "POST",
        "/api/v1/sync/supply",
        {"shipments": shipments},
        timeout=15,
    )


def subscribe_back_in_stock(payload: dict) -> dict:
    """Створити підписку Back-in-Stock у CORPUS CRM."""
    return _call_crm_api("POST", "/api/v1/internal/back-in-stock", payload)


def list_customer_back_in_stock(external_user_id: int) -> dict:
    """Завантажити підписки Back-in-Stock поточного клієнта з CORPUS CRM."""
    return _call_crm_api("GET", f"/api/v1/internal/back-in-stock/{external_user_id}")


def unsubscribe_back_in_stock(external_user_id: int, variant_id: int) -> dict:
    """Скасувати підписку Back-in-Stock поточного клієнта в CORPUS CRM."""
    return _call_crm_api(
        "DELETE", f"/api/v1/internal/back-in-stock/{external_user_id}/{variant_id}"
    )


def create_support_ticket(payload: dict) -> dict:
    """Створити тікет підтримки клієнта в CORPUS CRM."""
    return _call_crm_api("POST", "/api/v1/internal/tickets", payload)


def list_customer_tickets(external_user_id: int) -> dict:
    """Отримати тікети підтримки конкретного клієнта з CORPUS CRM."""
    return _call_crm_api("GET", f"/api/v1/internal/tickets/{external_user_id}")


def reply_customer_ticket(ticket_id: int, payload: dict) -> dict:
    """Надіслати відповідь клієнта у його тікет в CORPUS CRM."""
    return _call_crm_api(
        "POST", f"/api/v1/internal/tickets/{ticket_id}/messages", payload
    )


def list_customer_notifications(external_user_id: int) -> dict:
    """Отримати стрічку сповіщень клієнта з CORPUS CRM."""
    return _call_crm_api(
        "GET", f"/api/v1/internal/customers/{external_user_id}/notifications"
    )
