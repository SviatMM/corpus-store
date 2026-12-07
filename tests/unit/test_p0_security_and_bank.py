"""Параметризовані юніт-тести безпеки P0, CORPUS BANK та Pydantic ↔ CHECK."""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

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

_BANK_SRC = Path(__file__).resolve().parents[2] / "bank_service" / "src"


def _load_bank_module(module_name: str):
    """Імпортувати модуль CORPUS BANK ізольовано за шляхом без конфліктів із src/."""
    # 1. Завантажуємо модуль напряму з bank_service/src/
    spec = importlib.util.spec_from_file_location(
        f"_bank_test_{module_name}", _BANK_SRC / f"{module_name}.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# --- 1. CORPUS BANK CRYPTO & CONFIG ---


@pytest.mark.parametrize(
    ("provided", "expected", "outcome"),
    [
        ("cb_live_key_12345678", "cb_live_key_12345678", True),
        ("cb_live_key_12345678", "cb_live_key_12345679", False),
        ("", "", False),
        ("secret", "", False),
        ("", "secret", False),
    ],
)
def test_bank_verify_secret_equal_constant_time(
    provided: str, expected: str, outcome: bool
) -> None:
    """Порівняння секретів CORPUS BANK у constant-time відхиляє порожні рядки."""
    # 1. Завантажуємо криптомодуль банку
    bank_crypto = _load_bank_module("crypto")
    # 2. Звіряємо результат
    assert bank_crypto.verify_secret_equal(provided, expected) is outcome


def test_bank_production_config_rejects_default_secrets(monkeypatch) -> None:
    """BankSettings має __slots__ і блокує дефолтні секрети в APP_ENV=production."""
    # 1. Завантажуємо модуль конфігурації банку
    bank_config = _load_bank_module("config")
    assert hasattr(bank_config.BankSettings, "__slots__")

    # 2. У production без власних секретів — RuntimeError
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("BANK_MERCHANT_KEY", raising=False)
    monkeypatch.delenv("BANK_WEBHOOK_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="BANK_"):
        bank_config.load_bank_settings()

    # 3. Із власними секретами — конфіг валідний
    monkeypatch.setenv("BANK_MERCHANT_KEY", "prod_bank_merchant_key_secure_2026")
    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "prod_bank_webhook_secret_secure_2026")
    settings = bank_config.load_bank_settings()
    assert settings.app_env == "production"


# --- 2. HMAC WEBHOOK SIGNATURE & NON-ASCII JWT ---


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
    # 1. Генеруємо реальний підпис у модулі банку для секрету магазину
    bank_crypto = _load_bank_module("crypto")
    payload = b'{"event":"invoice.paid","order_id":42,"amount":"14800.00"}'
    valid_sig = bank_crypto.sign_webhook_payload(
        payload, store_settings.bank_webhook_secret
    )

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


# --- 3. PYDANTIC ↔ POSTGRESQL CHECK SYNCHRONIZATION ---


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
