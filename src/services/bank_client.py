"""HTTP-клієнт і Timestamp-HMAC верифікатор для зовнішнього сервісу CORPUS BANK."""

import hashlib
import hmac
import json
import logging
import time
import urllib.error
import urllib.request
from decimal import Decimal

from core import config as app_config
from core.exceptions import StoreError
from core.request_context import get_current_request_id

logger = logging.getLogger("corpus.bank_client")
_BANK_WEBHOOK_MAX_AGE_SECONDS = 300


def sign_bank_webhook_payload(
    raw_body: bytes,
    timestamp: str,
    secret: str | None = None,
) -> str:
    """Сформувати Timestamp-bound HMAC-SHA256 підпис sha256=... для вебхука банку."""
    # 1. Визначаємо секрет і прив'язуємо Unix timestamp до тіла запиту через крапку
    key = app_config.settings.bank_webhook_secret if secret is None else secret
    signed_input = f"{timestamp}.".encode() + raw_body
    digest = hmac.new(
        key.encode("utf-8"),
        signed_input,
        hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


def verify_bank_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    timestamp: str | None = None,
    *,
    max_age_seconds: int = _BANK_WEBHOOK_MAX_AGE_SECONDS,
    now_ts: int | None = None,
    secret: str | None = None,
) -> bool:
    """Перевірити Timestamp-bound HMAC-SHA256 підпис вебхука CORPUS BANK (±300 с)."""
    # 1. Валідуємо формат підпису sha256=<hex> та обов'язковий цілий Unix timestamp
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    if timestamp is None:
        return False
    ts_clean = str(timestamp).strip()
    if not ts_clean or not (ts_clean.isascii() and ts_clean.isdigit()):
        return False
    ts_val = int(ts_clean)

    # 2. Перевіряємо вікно свіжості (±max_age_seconds) для захисту від Replay Attack
    current_ts = int(time.time()) if now_ts is None else now_ts
    if abs(current_ts - ts_val) > max_age_seconds:
        return False

    # 3. Порівнюємо очікуваний і отриманий дайджест у constant-time
    expected = sign_bank_webhook_payload(raw_body, str(ts_val), secret=secret)
    return hmac.compare_digest(expected, signature_header.strip())


def _call_bank_api(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    timeout: int = 8,
) -> dict:
    """Виконати HTTP-запит до незалежного сервісу CORPUS BANK без системного проксі."""
    # 1. Будуємо запит без системного проксі з X-Merchant-Key і X-Request-ID
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"X-Merchant-Key": app_config.settings.bank_merchant_key}
    req_id = get_current_request_id()
    if req_id:
        headers["X-Request-ID"] = req_id
    raw: bytes | None = None
    if payload is not None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        f"{app_config.settings.bank_api_url}{path}",
        data=raw,
        method=method,
        headers=headers,
    )

    # 2. Виконуємо виклик і перетворюємо мережеві/HTTP помилки на StoreError
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed_err = json.loads(body)
            detail = (
                parsed_err.get("detail", body) if isinstance(parsed_err, dict) else body
            )
        except json.JSONDecodeError:
            detail = body
        raise StoreError(
            f"CORPUS BANK відхилив запит: {detail}",
            status_code=502 if exc.code >= 500 else exc.code,
        ) from exc
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не вдалося з'єднатися з CORPUS BANK: %s", exc)
        raise StoreError(
            "Сервіс CORPUS BANK тимчасово недоступний. Перевірте контейнер bank.",
            status_code=503,
        ) from exc


def fetch_bank_dashboard() -> dict:
    """Отримати дашборд інвойсів і ledger_checksum із CORPUS BANK (X-Merchant-Key)."""
    # 1. Запитуємо GET /api/v1/dashboard із заголовком X-Merchant-Key (таймаут 5 с)
    return _call_bank_api("GET", "/api/v1/dashboard", timeout=5)


def create_bank_invoice(
    *,
    order_id: int,
    amount: Decimal | float,
    customer_email: str,
    description: str,
) -> dict:
    """Створити платіжний інвойс у CORPUS BANK і повернути URL сторінки оплати."""
    # 1. Надсилаємо ідемпотентний запит на створення інвойсу з точною Decimal-сумою
    return _call_bank_api(
        "POST",
        "/api/v1/invoices",
        {
            "external_order_id": str(order_id),
            "idempotency_key": f"corpus-terrae-order-{order_id}",
            "amount": str(Decimal(str(amount)).quantize(Decimal("0.01"))),
            "description": description,
            "customer_email": customer_email,
            "return_url": app_config.settings.store_public_url,
        },
    )


def refund_bank_invoice(*, invoice_id: str, reason: str) -> dict:
    """Ініціювати повернення коштів на картку покупця в CORPUS BANK."""
    return _call_bank_api(
        "POST",
        f"/api/v1/invoices/{invoice_id}/refund",
        {"reason": reason},
    )
