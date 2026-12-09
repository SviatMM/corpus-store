"""Параметризовані юніт-тести безпеки P0, HMAC-вебхуків і Pydantic ↔ CHECK."""

import hashlib
import hmac
from decimal import Decimal

import pytest
from pydantic import ValidationError

from core.config import settings as store_settings
from core.security import decode_jwt_token
from schemas.admin import PosOrderItem, PosOrderRequest
from schemas.auth import AddressRequest, RegisterRequest
from schemas.catalog_studio import (
    StudioCollectionCreate,
    StudioProductCreate,
    StudioVariantCreate,
)
from schemas.order import CheckoutRequest
from schemas.supply import PurchaseOrderRequest
from services.bank_client import verify_bank_webhook_signature


def _sign_hmac_sha256(payload: bytes, secret: str) -> str:
    """Сформувати еталонний HMAC-SHA256 заголовок sha256=... для тесту контракту."""
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


# --- 1. HMAC WEBHOOK SIGNATURE & NON-ASCII JWT ---


@pytest.mark.parametrize(
    ("header_builder", "expected"),
    [
        (lambda sig: sig, True),
        (lambda sig: sig[:-2] + "00", False),
        (lambda sig: sig.replace("sha256=", "md5="), False),
        (lambda _sig: "", False),
        (lambda _sig: None, False),
    ],
)
def test_verify_bank_webhook_signature_matrix(header_builder, expected: bool) -> None:
    """Перевірка HMAC-SHA256 вебхуку приймає коректний підпис і блокує підробки."""
    # 1. Генеруємо еталонний HMAC-підпис за контрактом CORPUS BANK
    payload = b'{"event":"invoice.paid","order_id":42,"amount":"14800.00"}'
    valid_sig = _sign_hmac_sha256(payload, store_settings.bank_webhook_secret)

    # 2. Перевіряємо через store bank_client
    provided = header_builder(valid_sig)
    assert verify_bank_webhook_signature(payload, provided) is expected


@pytest.mark.parametrize(
    "bad_token",
    [
        "привіт.світ.підпис",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiLihqIifQ.кіриллиця",
        "not-even-three-parts",
    ],
)
def test_decode_jwt_rejects_non_ascii_cleanly(bad_token: str) -> None:
    """Не-ASCII токени кидають доменний ValueError, а не сирий UnicodeEncodeError."""
    with pytest.raises(ValueError, match="токен|Токен"):
        decode_jwt_token(bad_token)


# --- 2. PYDANTIC ↔ POSTGRESQL CHECK SYNCHRONIZATION ---


def test_studio_optional_fields_coerce_null_to_empty_string() -> None:
    """Студія PIM приймає None у необов'язкових полях і приводить до '' без 422."""
    # 1. Колекція з None у subtitle/season/description
    col = StudioCollectionCreate(
        slug="lot-006-test",
        code="LOT 006",
        title="Test Drop",
        subtitle=None,
        season=None,
        description=None,
    )
    assert col.subtitle == ""
    assert col.season == ""
    assert col.description == ""

    # 2. Товар із None у description
    prod = StudioProductCreate(
        slug="test-jacket-01",
        name="Test Jacket",
        category_id=1,
        description=None,
        variants=[
            StudioVariantCreate(
                sku="CT-TEST-01-M",
                size="M",
                color="Black",
                price=Decimal("4200.00"),
                weight_grams=450,
            )
        ],
    )
    assert prod.description == ""


@pytest.mark.parametrize("bad_slug", [" a ", "x", "   ", "BAD SLUG!"])
def test_studio_slug_rejects_short_or_whitespace(bad_slug: str) -> None:
    """Slug менше 2 символів після strip відхиляється Pydantic до БД CHECK."""
    with pytest.raises(ValidationError):
        StudioCollectionCreate(slug=bad_slug, code="LOT 9", title="Valid Title")


@pytest.mark.parametrize(
    "bad_price",
    [Decimal("0"), Decimal("-10"), Decimal("0.001"), Decimal("100000000.00")],
)
def test_studio_variant_price_matches_numeric_10_2(bad_price: Decimal) -> None:
    """Ціна SKU перевіряє точні межі NUMERIC(10, 2) CHECK (price > 0)."""
    with pytest.raises(ValidationError):
        StudioVariantCreate(
            sku="CT-TEST-01-M",
            size="M",
            color="Black",
            price=bad_price,
        )


@pytest.mark.parametrize("bad_cost", [Decimal("0.001"), Decimal("100000000.00")])
def test_supply_unit_cost_matches_numeric_10_2(bad_cost: Decimal) -> None:
    """Собівартість закупівлі у USD перевіряє межі NUMERIC(10, 2) до запису в БД."""
    with pytest.raises(ValidationError):
        PurchaseOrderRequest(
            supplier_id=1,
            variant_id=1,
            quantity=5,
            unit_cost_usd=bad_cost,
        )


def test_address_and_register_reject_whitespace_and_overlong_full_name() -> None:
    """ПІБ > 200 символів і пробільні місто/відділення блокуються Pydantic."""
    # 1. Пробіли в AddressRequest
    with pytest.raises(ValidationError):
        AddressRequest(city="   ", branch_or_street="Відділення №1")
    with pytest.raises(ValidationError):
        AddressRequest(city="Київ", branch_or_street=" a ")

    # 2. 3 × 75 = 227 > 200 символів ПІБ
    with pytest.raises(ValidationError):
        RegisterRequest(
            email="longname@example.com",
            password="password123",
            last_name="А" * 75,
            first_name="Б" * 75,
            middle_name="В" * 75,
        )


def test_checkout_and_pos_enforce_combined_limits() -> None:
    """Чекаут перевіряє city + branch <= 500, а POS — суму дубльованих SKU <= 50."""
    # 1. Переповнення city + composed_branch > 500 у CheckoutRequest
    with pytest.raises(ValidationError):
        CheckoutRequest(
            fulfillment_type="delivery",
            delivery_city="К" * 200,
            delivery_branch="В" * 290,
            building="12А",
            apartment="45",
        )

    # 2. Дубльований variant_id у POS: 30 + 30 = 60 > 50 (CHECK quantity <= 50)
    with pytest.raises(ValidationError):
        PosOrderRequest(
            customer_email="pos-test@example.com",
            customer_first_name="Іван",
            fulfillment_type="pickup",
            location_id=2,
            items=[
                PosOrderItem(variant_id=1, quantity=30),
                PosOrderItem(variant_id=1, quantity=30),
            ],
        )
