"""HTTP-клієнт і HMAC-SHA256 верифікатор для зовнішнього сервісу CORPUS BANK."""

import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from decimal import Decimal

from core.config import settings
from core.exceptions import StoreError

logger = logging.getLogger("corpus.bank_client")


def verify_bank_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Перевірити HMAC-SHA256 підпис вебхука від CORPUS BANK у constant-time."""
    # 1. Валідуємо формат заголовка sha256=<hex>
    if not signature_header or not signature_header.startswith("sha256="):
        return False

    # 2. Порівнюємо очікуваний і отриманий дайджест без витоку часу
    expected = (
        "sha256="
        + hmac.new(
            settings.bank_webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).hexdigest()
    )
    return hmac.compare_digest(expected, signature_header.strip())


def _call_bank_api(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    timeout: int = 8,
) -> dict:
    """Виконати HTTP-запит до незалежного сервісу CORPUS BANK без системного проксі."""
    # 1. Будуємо запит без системного проксі з опційним JSON-тілом для POST/PATCH
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"X-Merchant-Key": settings.bank_merchant_key}
    raw: bytes | None = None
    if payload is not None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        f"{settings.bank_api_url}{path}",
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
            detail = json.loads(body).get("detail", body)
        except Exception:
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
    """Отримати поточний дашборд інвойсів і ledger_checksum із CORPUS BANK."""
    # 1. Запитуємо GET /api/v1/dashboard без системного проксі з таймаутом 5 с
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
            "return_url": settings.store_public_url,
        },
    )


def refund_bank_invoice(*, invoice_id: str, reason: str) -> dict:
    """Ініціювати повернення коштів на картку покупця в CORPUS BANK."""
    return _call_bank_api(
        "POST",
        f"/api/v1/invoices/{invoice_id}/refund",
        {"reason": reason},
    )
