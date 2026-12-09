"""Юніт-тести клієнта та мосту Store ↔ CORPUS CRM (HMAC, Outbox allowlist, DTO)."""

import time

import pytest
from pydantic import ValidationError

from repositories.crm_outbox_repo import CRM_RELAY_EVENT_TYPES
from schemas.crm import (
    BackInStockSubscribeRequest,
    SupportTicketCreateRequest,
    SupportTicketMessageRequest,
)
from services.crm_client import sign_crm_payload, verify_crm_webhook_signature


@pytest.mark.parametrize(
    ("skew_seconds", "tamper_body", "expected"),
    [
        (0, False, True),
        (299, False, True),
        (-299, False, True),
        (301, False, False),
        (-301, False, False),
        (0, True, False),
    ],
)
def test_store_crm_timestamped_hmac_anti_replay(
    skew_seconds: int,
    tamper_body: bool,
    expected: bool,
) -> None:
    """Перевіряємо Timestamp-HMAC підпис і anti-replay вікно ±300 с у crm_client."""
    # 1. Підписуємо тіло події з фіксованою міткою часу
    secret = "test_crm_shared_secret_123456"
    now_ts = int(time.time())
    event_ts = now_ts + skew_seconds
    raw_body = b'{"event_type":"customer.vip_upgraded","external_user_id":42}'
    signature = sign_crm_payload(raw_body, str(event_ts), secret=secret)

    # 2. Перевіряємо верифікацію підпису на стороні магазину
    checked_body = raw_body + b" " if tamper_body else raw_body
    assert (
        verify_crm_webhook_signature(
            checked_body, str(event_ts), signature, secret=secret, now_ts=now_ts
        )
        is expected
    )


def test_crm_hmac_rejects_malformed_headers() -> None:
    """Некоректний timestamp або відсутній префікс sha256= завжди відхиляються."""
    raw = b'{"ok":true}'
    assert verify_crm_webhook_signature(raw, "not-a-ts", "sha256=abc") is False
    assert verify_crm_webhook_signature(raw, str(int(time.time())), "md5=abc") is False
    assert verify_crm_webhook_signature(raw, "", "") is False


def test_outbox_relay_allowlist_protects_bank_refund_retries() -> None:
    """Outbox Relay для CRM ніколи не забирає події банківського retry рефанду."""
    # 1. Критичні події Звірки з банком суворо відсутні в CRM allowlist
    assert "payment.refund_retry_required" not in CRM_RELAY_EVENT_TYPES
    assert "payment.late_webhook_refund_needed" not in CRM_RELAY_EVENT_TYPES

    # 2. Ключові події клієнта й поповнення складу присутні в allowlist
    for required in (
        "order.created",
        "payment.succeeded",
        "order.status_updated",
        "order.refunded",
        "supply.received",
        "stock.transferred",
    ):
        assert required in CRM_RELAY_EVENT_TYPES


def test_store_crm_bridge_schemas_validation() -> None:
    """Перевіряємо сувору валідацію DTO мосту Store ↔ CRM (extra=forbid)."""
    # 1. Валідні запити проходять нормалізацію
    bis = BackInStockSubscribeRequest(variant_id=12)
    assert bis.variant_id == 12

    ticket = SupportTicketCreateRequest(
        order_id=172,
        subject="  Питання по доставці  ",
        category="delivery",
        message="  Коли прибуде посилка?  ",
    )
    assert ticket.subject == "Питання по доставці"
    assert ticket.message == "Коли прибуде посилка?"

    msg = SupportTicketMessageRequest(body="  Дякую за відповідь!  ")
    assert msg.body == "Дякую за відповідь!"

    # 2. Зайві поля (Mass Assignment) або некоректні ID відхиляються ValidationError
    with pytest.raises(ValidationError):
        BackInStockSubscribeRequest(variant_id=0)
    with pytest.raises(ValidationError):
        BackInStockSubscribeRequest(variant_id=1, extra_field="hack")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SupportTicketCreateRequest(
            subject="x",
            category="delivery",
            message="ok message",
        )
    with pytest.raises(ValidationError):
        SupportTicketCreateRequest(
            subject="Valid subject",
            category="invalid_cat",  # type: ignore[arg-type]
            message="Valid message",
        )
