"""Параметризовані юніт-тести v0.6.0: промокоди, DTO-схеми та PIM Studio."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from logic.promo import calculate_discount, validate_promo_eligibility
from schemas.catalog_studio import (
    StudioLookbookCreate,
    StudioLookbookUpdate,
    StudioVariantUpdate,
)
from schemas.promo import PromoCreateRequest, PromoUpdateRequest, PromoValidateRequest


def _make_promo(**overrides: object) -> dict:
    """Побудувати базовий активний промокод для юніт-тестів бізнес-логіки."""
    base: dict = {
        "code": "VIP500",
        "discount_type": "fixed",
        "discount_value": Decimal("500.00"),
        "min_order_total": Decimal("0.00"),
        "valid_until": datetime.now(UTC) + timedelta(days=30),
        "is_active": True,
        "max_uses": 10,
        "used_count": 0,
        "per_user_limit": 2,
    }
    base.update(overrides)
    return base


# --- 1. ЛОГІКА ПРОМОКОДІВ (src/logic/promo.py) ---


@pytest.mark.parametrize(
    ("overrides", "user_used_count", "expected_match"),
    [
        ({"is_active": False}, 0, "деактивовано"),
        ({"max_uses": 5, "used_count": 5}, 0, "Ліміт використань"),
        ({"max_uses": 5, "used_count": 7}, 0, "Ліміт використань"),
        ({"per_user_limit": 1, "max_uses": 10, "used_count": 1}, 1, "максимальну"),
        ({"per_user_limit": 2, "max_uses": 10, "used_count": 3}, 3, "максимальну"),
        (
            {"valid_until": datetime.now(UTC) - timedelta(minutes=1)},
            0,
            "вже минув",
        ),
    ],
)
def test_promo_eligibility_and_discount_reject_invalid_states(
    overrides: dict,
    user_used_count: int,
    expected_match: str,
) -> None:
    """Неактивний, прострочений або вичерпаний промокод відхиляється ValueError."""
    # 1. Arrange: готуємо промокод із порушеним обмеженням
    promo = _make_promo(**overrides)

    # 2. Act & Assert: обидві функції відхиляють промокод із доменним повідомленням
    with pytest.raises(ValueError, match=expected_match):
        validate_promo_eligibility(promo, user_used_count=user_used_count)

    with pytest.raises(ValueError, match=expected_match):
        calculate_discount(
            Decimal("2000.00"),
            promo,
            user_used_count=user_used_count,
        )


@pytest.mark.parametrize(
    ("subtotal", "overrides", "user_used_count", "expected_discount"),
    [
        (
            Decimal("2500.00"),
            {"max_uses": 5, "used_count": 4, "per_user_limit": 2},
            1,
            Decimal("500.00"),
        ),
        (
            Decimal("3000.00"),
            {
                "discount_type": "percent",
                "discount_value": Decimal("15.00"),
                "max_uses": None,
                "used_count": 99,
                "per_user_limit": None,
            },
            10,
            Decimal("450.00"),
        ),
        (
            Decimal("320.00"),
            {"discount_type": "fixed", "discount_value": Decimal("500.00")},
            0,
            Decimal("320.00"),
        ),
        (
            Decimal("500.00"),
            {"discount_type": "fixed", "discount_value": Decimal("500.00")},
            0,
            Decimal("500.00"),
        ),
        (
            Decimal("0.00"),
            {"discount_type": "fixed", "discount_value": Decimal("500.00")},
            0,
            Decimal("0.00"),
        ),
    ],
)
def test_calculate_discount_valid_limits_and_subtotal_cap(
    subtotal: Decimal,
    overrides: dict,
    user_used_count: int,
    expected_discount: Decimal,
) -> None:
    """Чинний промокод у межах лімітів рахує знижку й обмежує фіксовану сумою кошика."""
    # 1. Arrange: будуємо валідний промокод у межах глобального й особистого лімітів
    promo = _make_promo(**overrides)

    # 2. Act: перевіряємо право на застосування та обчислюємо точну знижку в Decimal
    validate_promo_eligibility(promo, user_used_count=user_used_count)
    discount = calculate_discount(subtotal, promo, user_used_count=user_used_count)

    # 3. Assert: знижка точна, типу Decimal і ніколи не перевищує subtotal
    assert discount == expected_discount
    assert isinstance(discount, Decimal)
    assert discount <= subtotal


# --- 2. PYDANTIC DTO ПРОМОКОДІВ (src/schemas/promo.py) ---


@pytest.mark.parametrize(
    ("raw_code", "expected_code"),
    [
        ("  vip20 ", "VIP20"),
        ("sutura-2026", "SUTURA-2026"),
        ("  Ab  ", "AB"),
    ],
)
def test_promo_schemas_normalize_code_to_uppercase(
    raw_code: str,
    expected_code: str,
) -> None:
    """PromoCreateRequest і PromoValidateRequest очищують пробіли й піднімають код."""
    # 1. Arrange: беремо наївну дату без tzinfo для перевірки приведення до UTC
    naive_future = datetime.fromisoformat("2028-12-31T23:59:00")

    # 2. Act: створюємо DTO для створення й валідації промокоду
    create_dto = PromoCreateRequest(
        code=raw_code,
        discount_type="percent",
        discount_value=Decimal("20"),
        min_order_total=Decimal("1000"),
        valid_until=naive_future,
        max_uses=10,
        per_user_limit=2,
    )
    validate_dto = PromoValidateRequest(
        code=raw_code,
        subtotal=Decimal("2450.5"),
    )

    # 3. Assert: коди нормалізовано, суми округлено до копійок, дата в UTC
    assert create_dto.code == expected_code
    assert create_dto.discount_value == Decimal("20.00")
    assert create_dto.min_order_total == Decimal("1000.00")
    assert create_dto.valid_until.tzinfo == UTC
    assert validate_dto.code == expected_code
    assert validate_dto.subtotal == Decimal("2450.50")


@pytest.mark.parametrize(
    "payload",
    [
        {
            "code": "OVER100",
            "discount_type": "percent",
            "discount_value": Decimal("100.01"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "OVER150",
            "discount_type": "percent",
            "discount_value": Decimal("150.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "ZERO",
            "discount_type": "fixed",
            "discount_value": Decimal("0.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "NEGATIVE",
            "discount_type": "fixed",
            "discount_value": Decimal("-50.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "TINY",
            "discount_type": "fixed",
            "discount_value": Decimal("0.001"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": " a ",
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "X" * 41,
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
        },
        {
            "code": "BADMAX0",
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
            "max_uses": 0,
        },
        {
            "code": "BADMAXNEG",
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
            "max_uses": -3,
        },
        {
            "code": "BADUSER0",
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
            "per_user_limit": 0,
        },
        {
            "code": "BADUSERNEG",
            "discount_type": "fixed",
            "discount_value": Decimal("100.00"),
            "valid_until": datetime.now(UTC) + timedelta(days=5),
            "per_user_limit": -1,
        },
    ],
)
def test_promo_create_request_rejects_invalid_payloads(payload: dict) -> None:
    """PromoCreateRequest відхиляє % > 100, знижку <= 0, короткий код і ліміти <= 0."""
    # 1. Act & Assert: Pydantic має зупинити невалідний запит ще до БД
    with pytest.raises(ValidationError):
        PromoCreateRequest(**payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"code": " a ", "subtotal": Decimal("1000.00")},
        {"code": "   ", "subtotal": Decimal("1000.00")},
        {"code": "VIP10", "subtotal": Decimal("-0.01")},
        {"code": "VIP10", "subtotal": Decimal("100000000")},
        {"code": "VIP10", "subtotal": Decimal("NaN")},
    ],
)
def test_promo_validate_request_rejects_invalid_payloads(payload: dict) -> None:
    """PromoValidateRequest блокує занадто короткий код і некоректну суму кошика."""
    # 1. Act & Assert: невалідні вхідні поля піднімають ValidationError
    with pytest.raises(ValidationError):
        PromoValidateRequest(**payload)


@pytest.mark.parametrize(
    ("payload", "is_valid"),
    [
        ({"is_active": False}, True),
        (
            {"min_order_total": Decimal("1500.5"), "max_uses": 5, "per_user_limit": 1},
            True,
        ),
        ({"max_uses": None, "per_user_limit": None}, True),
        ({"max_uses": 0}, False),
        ({"max_uses": -2}, False),
        ({"per_user_limit": 0}, False),
        ({"per_user_limit": -1}, False),
        ({"min_order_total": Decimal("-1.00")}, False),
        ({"min_order_total": Decimal("100000000")}, False),
    ],
)
def test_promo_update_request_boundaries(payload: dict, is_valid: bool) -> None:
    """PromoUpdateRequest приймає валідні патчі й блокує ліміти <= 0 або < 0 суму."""
    # 1. Act & Assert: звіряємо прийняття або відхилення залежно від очікування
    if is_valid:
        dto = PromoUpdateRequest(**payload)
        if "min_order_total" in payload and payload["min_order_total"] is not None:
            assert dto.min_order_total == Decimal("1500.50")
    else:
        with pytest.raises(ValidationError):
            PromoUpdateRequest(**payload)


# --- 3. PYDANTIC DTO PIM STUDIO (src/schemas/catalog_studio.py) ---


@pytest.mark.parametrize(
    ("payload", "is_valid"),
    [
        ({"price": Decimal("4950.5")}, True),
        ({"size": " XL ", "color": " Онікс ", "weight_grams": 540}, True),
        ({"is_active": False}, True),
        ({}, True),
        ({"price": Decimal("0.001")}, False),
        ({"price": Decimal("0.00")}, False),
        ({"price": Decimal("-10.00")}, False),
        ({"price": Decimal("100000000")}, False),
        ({"price": Decimal("99999999.999")}, False),
        ({"price": Decimal("NaN")}, False),
        ({"size": "   "}, False),
        ({"color": "   "}, False),
        ({"weight_grams": 0}, False),
        ({"weight_grams": 50001}, False),
    ],
)
def test_studio_variant_update_boundaries(payload: dict, is_valid: bool) -> None:
    """StudioVariantUpdate блокує ціну поза NUMERIC(10, 2) і порожні рядки."""
    # 1. Act & Assert: перевіряємо валідні й гранично невалідні оновлення SKU
    if is_valid:
        dto = StudioVariantUpdate(**payload)
        if "price" in payload:
            assert dto.price == Decimal("4950.50")
        if "size" in payload:
            assert dto.size == "XL"
        if "color" in payload:
            assert dto.color == "Онікс"
    else:
        with pytest.raises(ValidationError):
            StudioVariantUpdate(**payload)


@pytest.mark.parametrize(
    ("payload", "is_valid"),
    [
        (
            {
                "collection_id": 1,
                "code": "  LB-07 ",
                "title": "  Кадр Сірого Граніту ",
                "subtitle": None,
                "image_url": "/static/assets/images/ct-terroni-shell.webp",
                "product_ids": [3, 1, 3],
            },
            True,
        ),
        (
            {
                "collection_id": 2,
                "code": "LB-08",
                "title": "Кадр Базальту",
                "image_url": "https://cdn.corpusterrae.ua/look-08.webp",
                "sort_order": 8,
                "is_active": False,
            },
            True,
        ),
        (
            {
                "collection_id": 1,
                "code": "LB-XSS",
                "title": "Небезпечний кадр",
                "image_url": "javascript:alert(1)",
            },
            False,
        ),
        (
            {
                "collection_id": 1,
                "code": "LB-TRAV",
                "title": "Обхід директорії",
                "image_url": "/static/../etc/passwd",
            },
            False,
        ),
        (
            {
                "collection_id": 1,
                "code": "LB-HTTP",
                "title": "Незахищений HTTP",
                "image_url": "http://cdn.corpusterrae.ua/look.png",
            },
            False,
        ),
        (
            {
                "collection_id": 1,
                "code": " x ",
                "title": "Короткий код",
                "image_url": "/static/assets/images/look.png",
            },
            False,
        ),
        (
            {
                "collection_id": 0,
                "code": "LB-09",
                "title": "Нульова колекція",
                "image_url": "/static/assets/images/look.png",
            },
            False,
        ),
        (
            {
                "collection_id": 1,
                "code": "LB-10",
                "title": "Невалідні товари",
                "image_url": "/static/assets/images/look.png",
                "product_ids": [1, 0],
            },
            False,
        ),
    ],
)
def test_studio_lookbook_create_validation(payload: dict, is_valid: bool) -> None:
    """StudioLookbookCreate приймає безпечні URL і блокує javascript:/traversal."""
    # 1. Act & Assert: перевіряємо нормалізацію валідних і відхилення небезпечних даних
    if is_valid:
        dto = StudioLookbookCreate(**payload)
        assert dto.code == payload["code"].strip()
        assert dto.title == payload["title"].strip()
        if payload.get("product_ids") == [3, 1, 3]:
            assert dto.product_ids == [3, 1]
            assert dto.subtitle == ""
    else:
        with pytest.raises(ValidationError):
            StudioLookbookCreate(**payload)


@pytest.mark.parametrize(
    ("payload", "is_valid"),
    [
        ({"title": "  Оновлений Lookbook ", "is_active": False}, True),
        (
            {
                "image_url": "https://cdn.corpusterrae.ua/look-updated.png",
                "product_ids": [5, 2, 5],
            },
            True,
        ),
        ({}, True),
        ({"image_url": "javascript:alert(1)"}, False),
        ({"image_url": "data:image/png;base64,AAAA"}, False),
        ({"image_url": "/static/../secret.png"}, False),
        ({"code": " a "}, False),
        ({"title": "   "}, False),
        ({"product_ids": [-1]}, False),
    ],
)
def test_studio_lookbook_update_validation(payload: dict, is_valid: bool) -> None:
    """StudioLookbookUpdate блокує XSS у image_url та некоректні часткові поля."""
    # 1. Act & Assert: звіряємо коректну дедуплікацію та відхилення XSS/меж
    if is_valid:
        dto = StudioLookbookUpdate(**payload)
        if "product_ids" in payload:
            assert dto.product_ids == [5, 2]
        if "title" in payload:
            assert dto.title == "Оновлений Lookbook"
    else:
        with pytest.raises(ValidationError):
            StudioLookbookUpdate(**payload)
