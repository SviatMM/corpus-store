"""Генерація метаданих оплати (PCI DSS SAQ-A), ПРРО-чеків, ТТН і кодів видачі."""

import secrets
from decimal import Decimal


def build_sandbox_payment(
    order_id: int,
    amount: Decimal,
    provider: str = "monobank_sandbox",
) -> dict:
    """Створити безпечний запис платежу (НУЛЬ номерів карток і CVV!)."""
    # 1. Генеруємо зовнішній ID платежу, ніби його повернув банк/PSP
    suffix = secrets.token_hex(6).upper()
    provider_payment_id = f"PSP-{order_id}-{suffix}"

    # 2. Повертаємо тільки безпечні посилальні метадані (рівень PCI DSS SAQ-A)
    return {
        "order_id": order_id,
        "provider": provider,
        "provider_payment_id": provider_payment_id,
        "amount": amount.quantize(Decimal("0.01")),
        "currency": "UAH",
        "status": "pending",
    }


def build_fiscal_receipt(
    order_id: int,
    payment_id: int,
    receipt_type: str = "sell",
) -> dict:
    """Сформувати фіскальний чек ПРРО (продаж або повернення) із QR-посиланням."""
    # 1. Формуємо унікальний фіскальний код (sandbox-аналог Checkbox / ДПС)
    prefix = "PRRO-SELL" if receipt_type == "sell" else "PRRO-RET"
    fiscal_code = f"{prefix}-{order_id}-{secrets.token_hex(4).upper()}"

    # 2. Повертаємо дані для збереження у таблицю fiscal_receipts
    return {
        "order_id": order_id,
        "payment_id": payment_id,
        "receipt_type": receipt_type,
        "fiscal_code": fiscal_code,
        "qr_url": f"https://cabinet.tax.gov.ua/cashregs/check?id={fiscal_code}",
        "status": "issued",
    }


def generate_ttn(carrier: str = "NovaPoshta") -> str:
    """Згенерувати номер накладної (ТТН) для відправлення зі складу."""
    if carrier.startswith("NovaPoshta"):
        prefix = "2045"
    elif carrier == "Ukrposhta":
        prefix = "0500"
    elif carrier == "Meest":
        prefix = "7700"
    else:
        prefix = "9900"
    digits = "".join(str(secrets.randbelow(10)) for _ in range(10))
    return f"{prefix}{digits}"


def generate_pickup_code(store_code: str, order_id: int) -> str:
    """Згенерувати код самовивозу для отримання у фізичному магазині."""
    short = store_code.replace("ST-", "")
    return f"PICKUP-{short}-{order_id}-{secrets.token_hex(2).upper()}"
