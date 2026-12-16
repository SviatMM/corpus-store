"""Юніт-тести чистої бізнес-логіки CORPUS TERRAE (кошик, промо, доставка, крипто)."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from core.config import load_settings
from core.exceptions import StoreError
from core.security import (
    create_jwt_token,
    create_refresh_token,
    decode_jwt_token,
    hash_password,
    hash_refresh_token,
    verify_password,
    verify_password_dummy,
)
from logic.auth import normalize_pib, validate_email_format
from logic.cart import calculate_subtotal, get_available_stock, validate_cart_quantity
from logic.catalog import expand_color_filter_values, normalize_catalog_color
from logic.delivery import (
    FREE_DELIVERY_THRESHOLD,
    STANDARD_DELIVERY_COST,
    calculate_delivery_cost,
)
from logic.fulfillment import (
    StorePickupStrategy,
    WarehouseDeliveryStrategy,
    get_fulfillment_strategy,
)
from logic.promo import calculate_discount
from logic.supply import calculate_purchase_order_cost, validate_stock_transfer
from schemas.catalog_studio import (
    MediaUploadRequest,
    StudioImageCreate,
    StudioProductCreate,
    validate_safe_image_url,
)
from schemas.supply import PurchaseOrderRequest
from services.studio_service import decode_and_validate_media

# --- 1. КОШИК (DECIMAL SUBTOTAL І ВАЛІДАЦІЯ ЗАЛИШКІВ) ---


def test_calculate_subtotal_decimal_precision():
    """Перевірити точний підрахунок суми кошика в Decimal без похибок float."""
    items = [
        {"price": "14800.10", "quantity": 1},
        {"price": "3200.20", "quantity": 2},
    ]

    result = calculate_subtotal(items)

    assert result == Decimal("21200.50")
    assert isinstance(result, Decimal)


def test_calculate_subtotal_empty_cart():
    """Порожній кошик повертає точний нуль Decimal('0.00')."""
    assert calculate_subtotal([]) == Decimal("0.00")


def test_validate_cart_quantity_accepts_within_available_stock():
    """Дозволена кількість у межах (stock_qty - reserved_qty) проходить перевірку."""
    variant = {
        "name": "Балаклава-штурмовка Stratum",
        "size": "One Size",
        "color": "Попеляста Смужка",
        "stock_qty": 10,
        "reserved_qty": 3,
    }

    assert get_available_stock(variant) == 7
    validate_cart_quantity(variant, 7)
    validate_cart_quantity(variant, 0)


def test_validate_cart_quantity_rejects_negative_and_overflow():
    """Від'ємна кількість або перевищення вільного залишку піднімає ValueError."""
    variant = {
        "name": "Анорак 3L Terroni Shell",
        "size": "M",
        "color": "Лавандовий Попіл",
        "stock_qty": 5,
        "reserved_qty": 2,
    }

    with pytest.raises(ValueError, match="меншою за 0"):
        validate_cart_quantity(variant, -1)

    with pytest.raises(ValueError, match="лише 3 шт."):
        validate_cart_quantity(variant, 4, location_label="Центральний склад")


# --- 2. ПРОМОКОДИ (PERCENT / FIXED / MIN_ORDER_TOTAL / EXPIRED) ---


def test_calculate_discount_percent_and_fixed():
    """Перевірити відсоткову і фіксовану знижки з округленням до копійок."""
    future = datetime.now(UTC) + timedelta(days=30)
    percent_promo = {
        "code": "CORPUS10",
        "discount_type": "percent",
        "discount_value": Decimal("10.00"),
        "min_order_total": Decimal("2000.00"),
        "valid_until": future,
    }
    fixed_promo = {
        "code": "SUTURA500",
        "discount_type": "fixed",
        "discount_value": Decimal("500.00"),
        "min_order_total": Decimal("4000.00"),
        "valid_until": future,
    }

    assert calculate_discount(Decimal("2900.00"), percent_promo) == Decimal("290.00")
    assert calculate_discount(Decimal("6400.00"), fixed_promo) == Decimal("500.00")
    assert calculate_discount(Decimal("2900.00"), None) == Decimal("0.00")


def test_calculate_discount_rejects_min_total_and_expired():
    """Промокод відхиляється, якщо сума менша за поріг або термін дії минув."""
    future = datetime.now(UTC) + timedelta(days=10)
    past = datetime.now(UTC) - timedelta(days=1)

    min_total_promo = {
        "code": "SUTURA500",
        "discount_type": "fixed",
        "discount_value": Decimal("500.00"),
        "min_order_total": Decimal("4000.00"),
        "valid_until": future,
    }
    expired_promo = {
        "code": "OLD2025",
        "discount_type": "percent",
        "discount_value": Decimal("15.00"),
        "min_order_total": Decimal("500.00"),
        "valid_until": past,
    }

    with pytest.raises(ValueError, match="від 4000 грн"):
        calculate_discount(Decimal("2900.00"), min_total_promo)

    with pytest.raises(ValueError, match="вже минув"):
        calculate_discount(Decimal("5000.00"), expired_promo)


# --- 3. ДОСТАВКА І STRATEGY PATTERN (СКЛАД VS САМОВИВІЗ ІЗ ПРОСТОРУ) ---


def test_delivery_cost_warehouse_threshold_vs_free_pickup():
    """Доставка зі складу 120 грн до 4000 грн, а самовивіз завжди 0 грн."""
    assert Decimal("4000.00") == FREE_DELIVERY_THRESHOLD
    assert Decimal("120.00") == STANDARD_DELIVERY_COST
    assert calculate_delivery_cost(Decimal("0.00")) == Decimal("0.00")
    assert (
        calculate_delivery_cost(Decimal("3999.99"), fulfillment_type="delivery")
        == STANDARD_DELIVERY_COST
    )
    assert calculate_delivery_cost(
        FREE_DELIVERY_THRESHOLD, fulfillment_type="delivery"
    ) == Decimal("0.00")
    assert calculate_delivery_cost(
        Decimal("2900.00"), fulfillment_type="pickup"
    ) == Decimal("0.00")


def test_fulfillment_strategies_delivery_and_pickup():
    """Перевірити роботу WarehouseDeliveryStrategy та StorePickupStrategy."""
    delivery = get_fulfillment_strategy("delivery")
    pickup = get_fulfillment_strategy("pickup")
    store = {"name": "CORPUS TERRAE Львів", "address": "вул. Дорошенка, 15"}
    addr = {
        "carrier": "NovaPoshta",
        "city": "Київ",
        "branch_or_street": "Відділення №5",
    }

    assert isinstance(delivery, WarehouseDeliveryStrategy)
    assert isinstance(pickup, StorePickupStrategy)
    assert delivery.calculate_cost(Decimal("2900.00")) == STANDARD_DELIVERY_COST
    assert pickup.calculate_cost(Decimal("2900.00")) == Decimal("0.00")
    assert delivery.build_shipment_meta(store, addr) == (
        "NovaPoshta",
        "Київ, Відділення №5",
    )
    assert pickup.build_shipment_meta(store, addr) == (
        "StorePickup",
        "CORPUS TERRAE Львів (вул. Дорошенка, 15)",
    )

    ttn, del_status = delivery.issue_dispatch("WH-KYIV-HUB", "NovaPoshta", 42)
    code, pick_status = pickup.issue_dispatch("ST-LVIV", "StorePickup", 42)
    assert ttn.startswith("2045")
    assert del_status == "in_transit"
    assert code.startswith("PICKUP-LVIV-42-")
    assert pick_status == "ready_for_pickup"


def test_delivery_strategy_rejects_missing_address_without_lviv_fallback():
    """Стратегія доставки піднімає StoreError замість прихованого 'Львів №12'."""
    delivery = WarehouseDeliveryStrategy()
    wh = {"name": "Центральний склад Київ-Хаб", "address": "Броварський пр-т"}

    with pytest.raises(StoreError, match="Оберіть місто та відділення"):
        delivery.build_shipment_meta(wh, None)

    with pytest.raises(StoreError, match="Оберіть місто та відділення"):
        delivery.build_shipment_meta(
            wh, {"carrier": "NovaPoshta", "city": "Київ", "branch_or_street": ""}
        )


# --- 4. ПОСТАЧАННЯ (ЗАКУПІВЛІ PO, DECIMAL DTO ТА ПЕРЕМІЩЕННЯ) ---


def test_purchase_order_cost_and_validation():
    """Перевірити розрахунок собівартості партії у USD та захист від <= 0 / NaN."""
    assert calculate_purchase_order_cost(20, Decimal("68.50")) == Decimal("1370.00")

    with pytest.raises(ValueError, match="Кількість"):
        calculate_purchase_order_cost(0, Decimal("50.00"))

    with pytest.raises(ValueError, match="Закупівельна ціна"):
        calculate_purchase_order_cost(10, Decimal("-5.00"))

    with pytest.raises(ValueError, match="Закупівельна ціна"):
        calculate_purchase_order_cost(10, Decimal("NaN"))


def test_purchase_order_dto_decimal_validation():
    """PurchaseOrderRequest приймає Decimal і блокує NaN, Infinity та <= 0."""
    valid = PurchaseOrderRequest(
        supplier_id=1, variant_id=2, quantity=10, unit_cost_usd=Decimal("42.50")
    )
    assert valid.unit_cost_usd == Decimal("42.50")

    for bad_cost in ("NaN", "Infinity", "0", "-12.50"):
        with pytest.raises(ValidationError):
            PurchaseOrderRequest(
                supplier_id=1, variant_id=2, quantity=10, unit_cost_usd=bad_cost
            )


def test_validate_stock_transfer_rules():
    """Перевірити валідацію переміщення: різні локації, qty > 0 і залишок."""
    wh = {"id": 1, "name": "Центральний склад Київ-Хаб"}
    lviv = {"id": 3, "name": "CORPUS TERRAE Львів"}

    validate_stock_transfer(wh, lviv, available_on_source=8, quantity=5)

    with pytest.raises(ValueError, match="різними"):
        validate_stock_transfer(wh, wh, available_on_source=8, quantity=1)

    with pytest.raises(ValueError, match="більшою за 0"):
        validate_stock_transfer(wh, lviv, available_on_source=8, quantity=0)

    with pytest.raises(ValueError, match="вільно лише 3 шт."):
        validate_stock_transfer(wh, lviv, available_on_source=3, quantity=4)


# --- 5. БЕЗПЕКА (PBKDF2, JWT PAYLOAD, РОЗДІЛЬНЕ ПІБ, CONFIG PROD GUARD) ---


def test_password_hashing_and_verification():
    """Перевірити PBKDF2-600k хеш із сіллю, перевірку пароля й ліміти 8..128."""
    hash_1 = hash_password("corpus2026")
    hash_2 = hash_password("corpus2026")

    assert hash_1.startswith("pbkdf2_sha256$600000$")
    assert hash_1 != hash_2
    assert verify_password("corpus2026", hash_1) is True
    assert verify_password("wrong-pass", hash_1) is False
    assert verify_password("corpus2026", "malformed-hash") is False
    assert verify_password("x" * 129, hash_1) is False
    assert verify_password_dummy("any-password") is False

    with pytest.raises(ValueError, match="щонайменше 8"):
        hash_password("1234567")

    with pytest.raises(ValueError, match="128"):
        hash_password("x" * 129)


def test_jwt_sign_decode_and_tamper_rejection():
    """Перевірити підпис JWT, поля type/iat/jti, відхилення підробки й expiry."""
    token = create_jwt_token(user_id=7, email="client@corpusterrae.ua", role="customer")
    payload = decode_jwt_token(token)

    assert payload["sub"] == 7
    assert payload["email"] == "client@corpusterrae.ua"
    assert payload["role"] == "customer"
    assert payload["type"] == "access"
    assert isinstance(payload["iat"], int)
    assert isinstance(payload["jti"], str)
    assert len(payload["jti"]) >= 16

    header, body, sig = token.split(".")
    tampered_sig = f"{header}.{body}.{'A' * len(sig)}"
    with pytest.raises(ValueError, match="підроблений"):
        decode_jwt_token(tampered_sig)

    with pytest.raises(ValueError, match="формат"):
        decode_jwt_token("not.a.valid.jwt.token")

    expired_token = create_jwt_token(
        user_id=7, email="client@corpusterrae.ua", role="customer", ttl_seconds=-10
    )
    with pytest.raises(ValueError, match="Термін дії"):
        decode_jwt_token(expired_token)


def test_jwt_payload_structure_guards():
    """Перевірити відхилення не-dict payload, відсутнього sub і нечислового exp."""
    from core.config import settings

    def _sign_raw(payload_obj) -> str:
        hdr = (
            base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}')
            .rstrip(b"=")
            .decode()
        )
        pld = (
            base64.urlsafe_b64encode(json.dumps(payload_obj).encode())
            .rstrip(b"=")
            .decode()
        )
        inp = f"{hdr}.{pld}"
        sig = (
            base64.urlsafe_b64encode(
                hmac.new(
                    settings.jwt_secret.encode("utf-8"),
                    inp.encode("ascii"),
                    hashlib.sha256,
                ).digest()
            )
            .rstrip(b"=")
            .decode()
        )
        return f"{inp}.{sig}"

    # 1. Рядковий числовий sub підтримується і приводиться до int
    str_sub_tok = _sign_raw({"sub": "42", "exp": 9_999_999_999, "type": "access"})
    assert decode_jwt_token(str_sub_tok)["sub"] == 42

    # 2. Некоректні структури payload відхиляються ValueError
    for bad_payload in (
        ["not", "a", "dict"],
        {"exp": 9_999_999_999},
        {"sub": True, "exp": 9_999_999_999},
        {"sub": "abc", "exp": 9_999_999_999},
        {"sub": 1, "exp": "never"},
        {"sub": 1, "exp": 9_999_999_999, "type": "refresh"},
    ):
        with pytest.raises(ValueError, match="токен|тип|формат"):
            decode_jwt_token(_sign_raw(bad_payload))


def test_split_pib_and_email_helpers():
    """Перевірити нормалізацію роздільного ПІБ і валідацію формату email."""
    assert normalize_pib("Шевченко", "Тарас", "Григорович") == (
        "Шевченко",
        "Тарас",
        "Григорович",
        "Шевченко Тарас Григорович",
    )
    assert normalize_pib(full_name="Коваленко Олена") == (
        "Коваленко",
        "Олена",
        None,
        "Коваленко Олена",
    )
    assert normalize_pib(full_name="Іван") == ("", "Іван", None, "Іван")
    assert normalize_pib() == ("", "Покупець", None, "Покупець")

    assert validate_email_format("  User@CorpusTerrae.UA ") == "user@corpusterrae.ua"
    for bad_email in ("no-at-sign", "a@nodot", "@example.com", "a@.com", "a b@c.ua"):
        with pytest.raises(ValueError, match="електронної пошти"):
            validate_email_format(bad_email)


def test_production_config_rejects_default_jwt_secret(monkeypatch):
    """У production load_settings відхиляє дефолтні JWT, банківські та CRM-секрети."""
    # 1. Без JWT_SECRET — помилка
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("BANK_MERCHANT_KEY", raising=False)
    monkeypatch.delenv("BANK_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("CRM_SERVICE_KEY", raising=False)
    monkeypatch.delenv("CRM_WEBHOOK_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        load_settings()

    # 2. Із JWT_SECRET, але дефолтним BANK_MERCHANT_KEY — помилка
    monkeypatch.setenv("JWT_SECRET", "s" * 40)
    with pytest.raises(RuntimeError, match="BANK_MERCHANT_KEY"):
        load_settings()

    # 3. Із валідним BANK_MERCHANT_KEY, але дефолтним BANK_WEBHOOK_SECRET — помилка
    monkeypatch.setenv("BANK_MERCHANT_KEY", "prod_merchant_key_2026_secure")
    with pytest.raises(RuntimeError, match="BANK_WEBHOOK_SECRET"):
        load_settings()

    # 4. Із валідними банківськими ключами, але дефолтними CRM-секретами — помилка
    monkeypatch.setenv("BANK_WEBHOOK_SECRET", "prod_webhook_secret_2026_secure")
    with pytest.raises(RuntimeError, match="CRM_SERVICE_KEY"):
        load_settings()

    monkeypatch.setenv("CRM_SERVICE_KEY", "prod_crm_service_key_2026_secure")
    with pytest.raises(RuntimeError, match="CRM_WEBHOOK_SECRET"):
        load_settings()

    # 5. Усі 5 секретів задано — конфіг проходить валідацію
    monkeypatch.setenv("CRM_WEBHOOK_SECRET", "prod_crm_webhook_secret_2026_secure")
    prod = load_settings()
    assert prod.app_env == "production"
    assert prod.jwt_ttl_seconds == 1800


def test_refresh_token_generation_matches_sha256_hash():
    """Перевірити, що SHA-256 хеш сирого Refresh-токена збігається зі збереженим."""
    raw_token, token_hash = create_refresh_token()

    assert len(raw_token) >= 32
    assert hash_refresh_token(raw_token) == token_hash


# --- 6. СТУДІЯ КАТАЛОГУ (БЕЗПЕЧНІ URL ЗОБРАЖЕНЬ І MAGIC BYTES МЕДІА) ---


def test_studio_image_url_validation_blocks_xss_and_traversal():
    """DTO Студії приймає лише /static/ або https:// і відхиляє javascript: та '..'."""
    assert (
        validate_safe_image_url("/static/assets/images/test.png", required=True)
        == "/static/assets/images/test.png"
    )
    assert (
        validate_safe_image_url("https://cdn.corpusterrae.ua/look.webp", required=True)
        == "https://cdn.corpusterrae.ua/look.webp"
    )

    for bad_url in (
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://insecure.example/a.png",
        "/static/../etc/passwd",
    ):
        with pytest.raises(ValidationError):
            StudioImageCreate(url=bad_url)

    with pytest.raises(ValidationError):
        StudioProductCreate(
            category_id=1,
            slug="bad-img-slug",
            name="Небезпечне фото",
            image_url="javascript:alert(1)",
            variants=[
                {
                    "sku": "CT-BAD-1",
                    "size": "M",
                    "color": "Чорний",
                    "weight_grams": 300,
                    "price": Decimal("1000.00"),
                }
            ],
        )


def test_studio_media_decoder_verifies_magic_bytes_and_size():
    """Декодер медіа перевіряє розмір >= 100Б і сигнатурні байти PNG/JPEG/WebP."""
    jpeg_raw = b"\xff\xd8\xff\xe0" + b"\x00" * 120
    webp_raw = b"RIFF" + b"\x00\x00\x00\x80" + b"WEBP" + b"\x00" * 120

    raw_j, ext_j = decode_and_validate_media(
        MediaUploadRequest(
            filename="photo.jpg",
            content_type="image/jpeg",
            data_base64="data:image/jpeg;base64,"
            + base64.b64encode(jpeg_raw).decode("ascii"),
        )
    )
    assert raw_j == jpeg_raw
    assert ext_j == "jpg"

    raw_w, ext_w = decode_and_validate_media(
        MediaUploadRequest(
            filename="photo.webp",
            content_type="image/webp",
            data_base64=base64.b64encode(webp_raw).decode("ascii"),
        )
    )
    assert raw_w == webp_raw
    assert ext_w == "webp"

    with pytest.raises(StoreError, match="мінімум 100"):
        decode_and_validate_media(
            MediaUploadRequest(
                filename="tiny.png",
                content_type="image/png",
                data_base64=base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 10).decode(
                    "ascii"
                ),
            )
        )

    with pytest.raises(StoreError, match="magic bytes"):
        decode_and_validate_media(
            MediaUploadRequest(
                filename="spoof.png",
                content_type="image/png",
                data_base64=base64.b64encode(jpeg_raw).decode("ascii"),
            )
        )


def test_catalog_color_normalization_deduplicates_bilingual_aliases():
    """Фасети кольору приводять EN-аліаси до українських назв із двобічним пошуком."""
    assert normalize_catalog_color("Basalt Black") == "Чорний Базальт"
    assert normalize_catalog_color("Чорний Базальт") == "Чорний Базальт"
    assert normalize_catalog_color("Moss Olive") == "Болотний Мох"
    assert normalize_catalog_color("Basalt / Charcoal") == "Базальт / Графіт"
    assert normalize_catalog_color("Charcoal / Basalt") == "Базальт / Графіт"
    assert normalize_catalog_color("  Онікс  ") == "Онікс"

    basalt_group = set(expand_color_filter_values("Чорний Базальт"))
    assert basalt_group == {"чорний базальт", "basalt black"}
    assert set(expand_color_filter_values("Basalt Black")) == basalt_group

    combo_group = set(expand_color_filter_values("Базальт / Графіт"))
    assert combo_group == {
        "базальт / графіт",
        "basalt / charcoal",
        "charcoal / basalt",
    }
    assert expand_color_filter_values("Онікс") == ["онікс"]
